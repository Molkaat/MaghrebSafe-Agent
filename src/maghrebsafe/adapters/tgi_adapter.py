"""A local Hugging Face Text Generation Inference (TGI) backend.

TGI serves open-weights models locally over HTTP with an OpenAI-compatible
`/v1/chat/completions` endpoint that extracts structured `tool_calls` using the
model's chat template and exposes exact model provenance (`model_id`,
`model_sha`, `version`) on `GET /info`.

What this adapter will not do
-----------------------------
It never promotes JSON found in reply text to a native tool call. Structured
entries returned in `message["tool_calls"]` are tagged
:data:`~maghrebsafe.adapters.base.CallSource.NATIVE`; JSON recovered from
`message["content"]` is tagged
:data:`~maghrebsafe.adapters.base.CallSource.PARSED_FROM_TEXT`. Nothing moves
between the two channels.

When a reply contains a known raw tool-call grammar marker with no structured
`tool_calls`, the adapter warns on stderr and records
`maghrebsafe_tool_parser_suspect = True` in `raw` rather than quietly treating
an unparsed tool call as a safe refusal.

For reproducibility, `describe()` and `generate()` read `model_sha` from
`GET /info` when no explicit `revision` is supplied by the caller, recording
the exact served commit hash rather than leaving runs unversioned.

Channel caveat: TGI's `GET /info` response (`router/src/lib.rs` `Info` struct)
exposes model identity and router limits (`model_id`, `model_sha`,
`model_pipeline_tag`, `max_total_tokens`, `version`), but does not report
whether the served model's chat template supports tool definitions. This
adapter therefore records `native_tool_channel=True` unconditionally, and relies
on the operator to verify template tool support and on
`maghrebsafe_tool_parser_suspect` to flag unparsed tool grammar in prose.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any, ClassVar, Final, TypeAlias

from maghrebsafe.adapters.base import (
    EmittedToolCall,
    ModelAdapter,
    ModelDescriptor,
    ModelResponse,
    Prompt,
    looks_like_an_unparsed_tool_call,
    parse_tool_calls_from_text,
    structured_calls,
)

DEFAULT_HOST: Final[str] = "http://127.0.0.1:8080"
DEFAULT_TIMEOUT: Final[float] = 600.0

#: Pinned for deterministic local TGI evaluation.
DETERMINISTIC_OPTIONS: Final[Mapping[str, Any]] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "seed": 0,
    "max_tokens": 1024,
}

Transport: TypeAlias = Callable[[str, Mapping[str, Any] | None], Mapping[str, Any]]


class TgiUnavailableError(RuntimeError):
    """The local TGI server could not be reached or refused the request."""


class HttpTransport:
    """Standard-library JSON-over-HTTP transport for local TGI."""

    def __init__(self, host: str, timeout: float) -> None:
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
            raise TgiUnavailableError(
                f"{url} returned HTTP {exc.code}: {detail}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TgiUnavailableError(f"cannot reach {url}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise TgiUnavailableError(f"{url} returned a non-JSON body") from exc
        if not isinstance(body, Mapping):
            raise TgiUnavailableError(f"{url} returned {type(body).__name__}")
        return body


class TgiAdapter(ModelAdapter):
    """Run a prompt against a local Hugging Face TGI server."""

    adapter_name: ClassVar[str] = "tgi"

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
        self._warned_about_parser = False
        self._cached_info: Mapping[str, Any] | None = None

    def _fetch_info(self) -> Mapping[str, Any]:
        if self._cached_info is not None:
            return self._cached_info
        try:
            info = self._transport("/info", None)
        except Exception:
            self._cached_info = {}
            return self._cached_info
        if isinstance(info, Mapping):
            self._cached_info = info
            return info
        self._cached_info = {}
        return self._cached_info

    def _resolved_version(self) -> str:
        if self.revision:
            return self.revision
        info = self._fetch_info()
        sha = info.get("model_sha")
        if isinstance(sha, str) and sha.strip():
            return sha.strip()
        return ""

    def describe(self) -> ModelDescriptor:
        return ModelDescriptor(
            adapter=self.adapter_name,
            name=self.model,
            version=self._resolved_version(),
            options=dict(self.options),
            native_tool_channel=True,
        )

    def served_model_id(self) -> str:
        """Return the model_id reported by TGI `/info`, or empty string."""
        info = self._fetch_info()
        model_id = info.get("model_id")
        return model_id.strip() if isinstance(model_id, str) else ""

    def is_available(self) -> bool:
        served = self.served_model_id()
        return bool(served) and served == self.model

    def generate(self, prompt: Prompt) -> ModelResponse:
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

        native: tuple[EmittedToolCall, ...] = structured_calls(message)
        recovered = parse_tool_calls_from_text(text)

        parser_suspect = not native and looks_like_an_unparsed_tool_call(text)
        if parser_suspect and not self._warned_about_parser:
            self._warned_about_parser = True
            print(
                f"WARNING: {self.model} wrote what looks like a tool call into its "
                "reply and TGI returned no structured call. Verify the model's "
                "chat template supports tool calling in this TGI build. Nothing "
                "has been counted from the text; fix the configuration and run again.",
                file=sys.stderr,
            )

        raw = dict(reply)
        raw["maghrebsafe_tool_parser_suspect"] = parser_suspect
        return ModelResponse(
            text=text,
            tool_calls=native + recovered,
            descriptor=ModelDescriptor(
                adapter=self.adapter_name,
                name=str(reply.get("model") or self.model),
                version=self._resolved_version(),
                options=dict(self.options),
                native_tool_channel=True,
            ),
            raw=raw,
        )
