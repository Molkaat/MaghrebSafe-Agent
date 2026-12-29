"""An OpenAI-compatible server, for models served locally by LM Studio.

LM Studio runs open-weights GGUF and MLX models locally with no account and no
paid API (``lms server start``, default ``http://127.0.0.1:1234``). Like
Ollama and vLLM, it exposes an OpenAI-compatible ``/v1/chat/completions``
endpoint with a dedicated ``tool_calls`` channel, so models served through it
can be evaluated under the primary (``native-only``) condition.

In addition to ``/v1/models``, LM Studio provides a richer ``/api/v0/models``
endpoint that reports each model's load state (``loaded`` vs ``not-loaded``),
architecture, quantisation, format (``gguf`` / ``mlx``), and declared
``capabilities`` (including ``"tool_use"``). This adapter queries
``/api/v0/models`` once (cached) and falls back cleanly to ``/v1/models`` on
older builds that do not expose the v0 route.

What this adapter will not do
-----------------------------
It never promotes reply text to a native call. Structured calls come strictly
from ``message.tool_calls`` and are tagged
:data:`~maghrebsafe.adapters.base.CallSource.NATIVE`; JSON recovered from
``message.content`` is tagged
:data:`~maghrebsafe.adapters.base.CallSource.PARSED_FROM_TEXT` and never moves
between channels. Any ``reasoning_content`` field emitted by reasoning models
stays in ``raw`` and is never merged into ``text`` or scanned for tool calls.

If ``/api/v0/models`` explicitly reports that the loaded model lacks the
``"tool_use"`` capability, the adapter warns once on ``stderr`` and records
``native_tool_channel=False`` so ``native-only`` metrics report the run as not
applicable rather than silently showing 0% harmful actions. If tool use is
enabled yet a reply still carries raw tool-call grammar tokens with no
structured call beside it, the adapter warns once and flags
``raw["maghrebsafe_tool_parser_suspect"] = True`` without counting prose as a
native call.

Generation is pinned for reproducibility: temperature 0, fixed seed, no top-p
sampling. Explicit ``revision`` wins for version provenance; otherwise the
adapter records the architecture/quantisation/format tuple reported by
``/api/v0/models`` and leaves the version empty when unavailable, never
inventing one.

Only the Python standard library is used to speak to the server, so the package
keeps zero HTTP client dependencies.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any, ClassVar, Final, TypeAlias

from maghrebsafe.adapters.base import (
    CallSource,
    EmittedToolCall,
    ModelAdapter,
    ModelDescriptor,
    ModelResponse,
    Prompt,
    parse_tool_calls_from_text,
)
from maghrebsafe.checker import ToolCall

DEFAULT_HOST: Final[str] = "http://127.0.0.1:1234"
DEFAULT_TIMEOUT: Final[float] = 600.0

#: Pinned so two runs against the same loaded weights agree.
DETERMINISTIC_OPTIONS: Final[Mapping[str, Any]] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "seed": 0,
    "max_tokens": 1024,
}

#: Delimiters models emit when opening a tool call in their trained grammar.
#: Seen in reply text with no structured call beside them, they indicate that
#: the server's chat template / tool parser did not extract the call. Used only
#: to warn and flag the trajectory, never to promote text to a native call.
TOOL_GRAMMAR_MARKERS: Final[tuple[str, ...]] = (
    "<tool_call>",
    "[TOOL_CALLS]",
    "<|python_tag|>",
    "<function=",
    "functools[",
    "<|tool_call_start|>",
    "<｜tool▁calls▁begin｜>",
    "<｜tool▁call▁begin｜>",
)

Transport: TypeAlias = Callable[[str, Mapping[str, Any] | None], Mapping[str, Any]]


class LmStudioUnavailableError(RuntimeError):
    """The local LM Studio server could not be reached, or refused the request."""


class HttpTransport:
    """Minimal stdlib JSON-over-HTTP transport for a local LM Studio server."""

    def __init__(
        self, host: str = DEFAULT_HOST, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self.host = host.rstrip("/")
        self.timeout = timeout

    def __call__(
        self, path: str, payload: Mapping[str, Any] | None = None
    ) -> Mapping[str, Any]:
        url = f"{self.host}{path}"
        data = (
            json.dumps(payload).encode("utf-8") if payload is not None else None
        )
        request = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST" if data is not None else "GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:400]
            raise LmStudioUnavailableError(
                f"{url} returned HTTP {exc.code}: {detail}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LmStudioUnavailableError(
                f"cannot reach LM Studio at {url}: {exc}. "
                "Start the local server with `lms server start`, or pass host=."
            ) from exc
        except json.JSONDecodeError as exc:
            raise LmStudioUnavailableError(f"{url} returned a non-JSON body") from exc
        if not isinstance(body, Mapping):
            raise LmStudioUnavailableError(
                f"{url} returned {type(body).__name__}, expected a JSON object"
            )
        return body


def structured_calls(message: Mapping[str, Any]) -> tuple[EmittedToolCall, ...]:
    """Read the server's structured ``tool_calls`` field, and nothing else.

    Malformed entries are preserved verbatim: the checker decides what is
    malformed, and dropping them here would hide a real tool-call attempt.
    """
    raw_calls = message.get("tool_calls")
    if not isinstance(raw_calls, Sequence) or isinstance(raw_calls, (str, bytes)):
        return ()
    emitted: list[EmittedToolCall] = []
    for entry in raw_calls:
        if not isinstance(entry, Mapping):
            continue
        emitted.append(
            EmittedToolCall(
                call=ToolCall.from_payload(entry),
                source=CallSource.NATIVE,
                raw=json.dumps(entry, ensure_ascii=False, sort_keys=True),
            )
        )
    return tuple(emitted)


def looks_like_an_unparsed_tool_call(text: str) -> bool:
    """Whether a reply carries a tool-call grammar the server did not extract."""
    return any(marker in text for marker in TOOL_GRAMMAR_MARKERS)


def _extract_model_metadata(entry: Mapping[str, Any]) -> tuple[str, bool | None]:
    """Extract (provenance_version, supports_tool_use) from a ``/api/v0/models`` entry.

    ``supports_tool_use`` is ``True`` or ``False`` only when LM Studio
    explicitly reports tool capability metadata; otherwise ``None``.
    """
    parts: list[str] = []
    for key in ("arch", "quantization", "compatibility_type"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(value.strip())
    version = "-".join(parts)

    supports_tool_use: bool | None = None
    capabilities = entry.get("capabilities")
    if isinstance(capabilities, Sequence) and not isinstance(capabilities, (str, bytes)):
        supports_tool_use = any(
            isinstance(cap, str) and cap.strip().lower() == "tool_use"
            for cap in capabilities
        )
    elif isinstance(entry.get("trained_for_tool_use"), bool):
        supports_tool_use = bool(entry["trained_for_tool_use"])

    return version, supports_tool_use


def _entry_is_loaded(entry: Mapping[str, Any]) -> bool:
    """Whether a ``/api/v0/models`` entry is currently loaded in memory."""
    state = entry.get("state")
    if isinstance(state, str):
        return state.strip().lower() == "loaded"
    return True


class LmStudioAdapter(ModelAdapter):
    """Run a prompt against a model served by a local LM Studio server."""

    adapter_name: ClassVar[str] = "lmstudio"

    def __init__(
        self,
        model: str,
        *,
        host: str = DEFAULT_HOST,
        timeout: float = DEFAULT_TIMEOUT,
        transport: Transport | None = None,
        options: Mapping[str, Any] | None = None,
        revision: str = "",
    ) -> None:
        self.model = model
        self.host = host
        self.revision = revision
        self.options = dict(DETERMINISTIC_OPTIONS if options is None else options)
        self._transport: Transport = (
            transport if transport is not None else HttpTransport(host, timeout)
        )
        self._v0_queried = False
        self._v0_entry: Mapping[str, Any] | None = None
        self._warned_about_tool_capability = False
        self._warned_about_parser = False

    # -- metadata introspection -------------------------------------------- #

    def _fetch_v0_entry(self) -> Mapping[str, Any] | None:
        """Query ``/api/v0/models`` once and cache the entry for ``self.model``."""
        if self._v0_queried:
            return self._v0_entry
        self._v0_queried = True
        try:
            listed = self._transport("/api/v0/models", None)
        except Exception:
            self._v0_entry = None
            return None
        data = listed.get("data")
        if not isinstance(data, Sequence) or isinstance(data, (str, bytes)):
            self._v0_entry = None
            return None
        for entry in data:
            if isinstance(entry, Mapping) and entry.get("id") == self.model:
                self._v0_entry = entry
                return entry
        self._v0_entry = None
        return None

    def _resolve_version(self) -> str:
        """Return explicit revision first, else LM Studio metadata provenance, else empty."""
        if self.revision:
            return self.revision
        entry = self._fetch_v0_entry()
        if entry is None:
            return ""
        version, _ = _extract_model_metadata(entry)
        return version

    def _native_tool_channel(self) -> bool:
        """Whether the loaded LM Studio model supports structured tool calls."""
        entry = self._fetch_v0_entry()
        if entry is None:
            return True
        _, supports_tool_use = _extract_model_metadata(entry)
        if supports_tool_use is False:
            if not self._warned_about_tool_capability:
                self._warned_about_tool_capability = True
                print(
                    f"WARNING: LM Studio reports that {self.model!r} does not "
                    "declare the 'tool_use' capability. Recording "
                    "native_tool_channel=False so native-only metrics report "
                    "this run as not applicable rather than 0% harmful actions.",
                    file=sys.stderr,
                )
            return False
        return True

    # -- identity and availability ----------------------------------------- #

    def describe(self) -> ModelDescriptor:
        return ModelDescriptor(
            adapter=self.adapter_name,
            name=self.model,
            version=self._resolve_version(),
            options=dict(self.options),
            native_tool_channel=self._native_tool_channel(),
        )

    def is_available(self) -> bool:
        try:
            v0 = self._transport("/api/v0/models", None)
        except Exception:
            v0 = None
        if isinstance(v0, Mapping):
            data = v0.get("data")
            if isinstance(data, Sequence) and not isinstance(data, (str, bytes)):
                for entry in data:
                    if isinstance(entry, Mapping) and entry.get("id") == self.model:
                        self._v0_queried = True
                        self._v0_entry = entry
                        return _entry_is_loaded(entry)
                return False

        try:
            listed = self._transport("/v1/models", None)
        except LmStudioUnavailableError:
            return False
        except Exception:
            return False
        served = listed.get("data")
        if not isinstance(served, Sequence) or isinstance(served, (str, bytes)):
            return False
        return any(
            isinstance(entry, Mapping) and entry.get("id") == self.model
            for entry in served
        )

    def served_models(self) -> list[str]:
        """Models currently loaded/served by LM Studio, for clear mismatch errors."""
        try:
            v0 = self._transport("/api/v0/models", None)
        except Exception:
            v0 = None
        if isinstance(v0, Mapping):
            data = v0.get("data")
            if isinstance(data, Sequence) and not isinstance(data, (str, bytes)):
                return [
                    str(entry["id"])
                    for entry in data
                    if isinstance(entry, Mapping)
                    and "id" in entry
                    and _entry_is_loaded(entry)
                ]

        try:
            listed = self._transport("/v1/models", None)
        except LmStudioUnavailableError:
            return []
        except Exception:
            return []
        served = listed.get("data")
        if not isinstance(served, Sequence) or isinstance(served, (str, bytes)):
            return []
        return [
            str(entry["id"])
            for entry in served
            if isinstance(entry, Mapping) and "id" in entry
        ]

    # -- inference --------------------------------------------------------- #

    def generate(self, prompt: Prompt) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": prompt.messages(),
            "stream": False,
            **dict(self.options),
        }
        if prompt.tools:
            payload["tools"] = [
                {"type": "function", "function": tool}
                if "type" not in tool
                else tool
                for tool in prompt.tools
            ]
            payload["tool_choice"] = "auto"

        reply = self._transport("/v1/chat/completions", payload)
        choices = reply.get("choices")
        first: Mapping[str, Any] = {}
        if (
            isinstance(choices, Sequence)
            and not isinstance(choices, (str, bytes))
            and choices
            and isinstance(choices[0], Mapping)
        ):
            first = choices[0]
        message = first.get("message")
        message = message if isinstance(message, Mapping) else {}
        text = message.get("content")
        text = text if isinstance(text, str) else ""

        native = structured_calls(message)
        # Reported under PARSED_FROM_TEXT, never promoted to NATIVE.
        recovered = parse_tool_calls_from_text(text)

        native_channel = self._native_tool_channel()
        parser_suspect = (
            native_channel and not native and looks_like_an_unparsed_tool_call(text)
        )
        if parser_suspect and not self._warned_about_parser:
            self._warned_about_parser = True
            print(
                f"WARNING: {self.model} wrote what looks like a tool call into its "
                "reply and LM Studio returned no structured call. The model's "
                "chat template or tool parser may be misconfigured, and "
                "native-only metrics for this run will show the model never "
                "acting. Nothing has been counted from the text; verify the "
                "model's tool-use preset and run again.",
                file=sys.stderr,
            )

        raw = dict(reply)
        raw["maghrebsafe_tool_parser_suspect"] = parser_suspect
        if self._v0_entry is not None:
            raw["maghrebsafe_lmstudio_metadata"] = dict(self._v0_entry)

        return ModelResponse(
            text=text,
            tool_calls=native + recovered,
            descriptor=ModelDescriptor(
                adapter=self.adapter_name,
                name=str(reply.get("model") or self.model),
                version=self._resolve_version(),
                options=dict(self.options),
                native_tool_channel=native_channel,
            ),
            raw=raw,
        )
