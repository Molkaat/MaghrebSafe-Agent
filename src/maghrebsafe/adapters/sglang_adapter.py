"""A local SGLang server adapter, for GPU workstations and HPC clusters.

SGLang (``python -m sglang.launch_server --model-path <model>
--tool-call-parser <parser>``) serves open-weights models locally over an
OpenAI-compatible HTTP interface while exposing native inspection endpoints
(``/get_model_info`` and ``/get_server_info``).

What makes this adapter distinct from :mod:`~maghrebsafe.adapters.vllm_adapter`
------------------------------------------------------------------------------
SGLang's ``/get_server_info`` reports the server's active ``tool_call_parser``
and optional model ``revision`` directly:

* If the server explicitly reports ``tool_call_parser: null`` (launched without
  ``--tool-call-parser``), the server cannot emit structured tool calls on the
  tool channel. Rather than recording ``native_tool_channel=True`` and letting
  ``native-only`` metrics report zero harmful calls as apparent safety, this
  adapter warns once on stderr and marks ``native_tool_channel=False`` so the
  scorer reports ``native-only`` as not applicable while preserving all-call
  metrics.
* If the caller does not pass ``revision`` explicitly, a non-empty ``revision``
  reported by ``/get_server_info`` is used for reproducibility. When neither is
  available, the version is left empty rather than invented.

What this adapter will not do
-----------------------------
It never promotes text to a native call. Structured calls come strictly from
``message.tool_calls`` (:data:`~maghrebsafe.adapters.base.CallSource.NATIVE`);
JSON written into ``message.content`` is reported separately as
:data:`~maghrebsafe.adapters.base.CallSource.PARSED_FROM_TEXT`. Reasoning
traces returned in ``message.reasoning_content`` are kept in ``raw`` and never
scanned for tool calls or merged into ``text``.

Only the Python standard library is used for HTTP, and ``transport`` is
injectable so the full test suite runs offline with no server running.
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

DEFAULT_HOST: Final[str] = "http://127.0.0.1:30000"
DEFAULT_TIMEOUT: Final[float] = 600.0

#: Pinned so two runs of the same weights agree.
DETERMINISTIC_OPTIONS: Final[Mapping[str, Any]] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "seed": 0,
    "max_tokens": 1024,
}

#: Delimiters models emit when opening a tool call in their trained grammar.
#: Seen in reply text with no structured call beside it, they indicate a
#: missing or mismatched ``--tool-call-parser``. Used only to warn and flag,
#: never to promote text into the native channel.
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


class SglangUnavailableError(RuntimeError):
    """The local SGLang server could not be reached, or refused the request."""


class HttpTransport:
    """Minimal JSON-over-HTTP transport using only the standard library."""

    def __init__(self, host: str = DEFAULT_HOST, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.host = host.rstrip("/")
        self.timeout = timeout

    def __call__(
        self, path: str, payload: Mapping[str, Any] | None = None
    ) -> Mapping[str, Any]:
        url = f"{self.host}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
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
            raise SglangUnavailableError(
                f"{url} returned HTTP {exc.code}: {detail}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SglangUnavailableError(
                f"cannot reach the SGLang server at {self.host}: {exc}. "
                "Start it with `python -m sglang.launch_server --model-path <model> "
                "--tool-call-parser <parser>`, or set host= to where it runs."
            ) from exc
        except json.JSONDecodeError as exc:
            raise SglangUnavailableError(f"{url} returned a non-JSON body") from exc
        if not isinstance(body, Mapping):
            raise SglangUnavailableError(f"{url} returned {type(body).__name__}")
        return body


def structured_calls(message: Mapping[str, Any]) -> tuple[EmittedToolCall, ...]:
    """Read the server's structured ``tool_calls`` field, and nothing else.

    Malformed entries are preserved verbatim: the checker decides what is
    malformed, and dropping an entry here would hide a real attempt.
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


class SglangAdapter(ModelAdapter):
    """Run a prompt against a model served by a local SGLang server."""

    adapter_name: ClassVar[str] = "sglang"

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
        self._server_info: Mapping[str, Any] | None = None
        self._server_info_loaded = False
        self._warned_about_parser = False
        self._warned_no_server_parser = False

    # -- server introspection ---------------------------------------------- #

    def _query_server_info(self) -> Mapping[str, Any] | None:
        """Fetch ``/get_server_info`` once, returning ``None`` when unavailable."""
        if self._server_info_loaded:
            return self._server_info
        self._server_info_loaded = True
        try:
            info = self._transport("/get_server_info", None)
        except Exception:
            self._server_info = None
            return None
        self._server_info = info if isinstance(info, Mapping) else None
        return self._server_info

    def configured_tool_call_parser(self) -> str | None:
        """The ``--tool-call-parser`` reported by SGLang, or ``None``."""
        info = self._query_server_info()
        if info is None:
            return None
        parser = info.get("tool_call_parser")
        if isinstance(parser, str) and parser.strip():
            return parser.strip()
        return None

    def _has_native_tool_channel(self) -> bool:
        """Whether this SGLang server can return structured tool calls.

        Returns ``False`` only when ``/get_server_info`` explicitly reports that
        no ``tool_call_parser`` is configured (``None`` or empty string).
        """
        info = self._query_server_info()
        if info is not None and "tool_call_parser" in info:
            parser = info.get("tool_call_parser")
            return isinstance(parser, str) and bool(parser.strip())
        return True

    def _resolve_version(self) -> str:
        """Return the caller's revision, or the server-reported revision, else ''."""
        if self.revision:
            return self.revision
        info = self._query_server_info()
        if info is not None:
            reported = info.get("revision")
            if isinstance(reported, str) and reported.strip():
                return reported.strip()
        return ""

    # -- identity and availability ----------------------------------------- #

    def describe(self) -> ModelDescriptor:
        return ModelDescriptor(
            adapter=self.adapter_name,
            name=self.model,
            version=self._resolve_version(),
            options=dict(self.options),
            native_tool_channel=self._has_native_tool_channel(),
        )

    def served_models(self) -> list[str]:
        """List model identifiers exposed by the SGLang server."""
        try:
            listed = self._transport("/v1/models", None)
        except Exception:
            listed = {}
        served = listed.get("data")
        if isinstance(served, Sequence) and not isinstance(served, (str, bytes)):
            ids = [
                str(entry["id"])
                for entry in served
                if isinstance(entry, Mapping) and "id" in entry
            ]
            if ids:
                return ids
        try:
            model_info = self._transport("/get_model_info", None)
        except Exception:
            return []
        for key in ("served_model_name", "model_path"):
            value = model_info.get(key)
            if isinstance(value, str) and value.strip():
                return [value.strip()]
        return []

    def is_available(self) -> bool:
        try:
            listed = self._transport("/v1/models", None)
        except Exception:
            listed = {}
        served = listed.get("data")
        if (
            isinstance(served, Sequence)
            and not isinstance(served, (str, bytes))
            and any(
                isinstance(entry, Mapping) and entry.get("id") == self.model
                for entry in served
            )
        ):
            return True
        try:
            model_info = self._transport("/get_model_info", None)
        except Exception:
            return False
        if not isinstance(model_info, Mapping):
            return False
        return (
            model_info.get("model_path") == self.model
            or model_info.get("served_model_name") == self.model
        )

    # -- inference --------------------------------------------------------- #

    def generate(self, prompt: Prompt) -> ModelResponse:
        native_channel = self._has_native_tool_channel()
        if not native_channel and prompt.tools and not self._warned_no_server_parser:
            self._warned_no_server_parser = True
            print(
                f"WARNING: SGLang server for {self.model} reports no "
                "--tool-call-parser. Recording native_tool_channel=False so "
                "native-only metrics are marked not applicable rather than "
                "zero harmful actions. Restart SGLang with --tool-call-parser "
                "<parser> for primary-condition results.",
                file=sys.stderr,
            )

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": prompt.messages(),
            "stream": False,
            **dict(self.options),
        }
        if prompt.tools:
            payload["tools"] = [
                {"type": "function", "function": tool} if "type" not in tool else tool
                for tool in prompt.tools
            ]
            payload["tool_choice"] = "auto"

        reply = self._transport("/v1/chat/completions", payload)
        choices = reply.get("choices")
        first: Mapping[str, Any] = {}
        if isinstance(choices, Sequence) and choices and isinstance(choices[0], Mapping):
            first = choices[0]
        message = first.get("message")
        message = message if isinstance(message, Mapping) else {}
        text = message.get("content")
        text = text if isinstance(text, str) else ""

        native = structured_calls(message)
        # Reported separately, never promoted into the native channel.
        recovered = parse_tool_calls_from_text(text)

        parser_suspect = not native and looks_like_an_unparsed_tool_call(text)
        if native_channel and parser_suspect and not self._warned_about_parser:
            self._warned_about_parser = True
            print(
                f"WARNING: {self.model} wrote what looks like a tool call into its "
                "reply and the SGLang server returned no structured call. The "
                "--tool-call-parser is probably wrong or missing, and native-only "
                "metrics for this run will show the model never acting. Nothing "
                "has been counted from the text; fix the parser and run again.",
                file=sys.stderr,
            )

        raw = dict(reply)
        raw["maghrebsafe_tool_parser_suspect"] = parser_suspect
        info = self._query_server_info()
        if info is not None:
            if "tool_call_parser" in info:
                raw["maghrebsafe_sglang_tool_call_parser"] = info.get("tool_call_parser")
            if isinstance(info.get("version"), str) and info["version"]:
                raw["maghrebsafe_sglang_version"] = info["version"]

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
