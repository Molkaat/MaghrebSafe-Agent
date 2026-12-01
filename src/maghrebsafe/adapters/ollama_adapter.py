"""The primary inference path: a local Ollama server.

Ollama runs models on the machine in front of you, needs no account and costs
nothing, which is why it is the default. It also exposes native tool calling, so
the text a model writes and the calls it emits arrive on separate channels --
exactly the separation this benchmark measures.

Target models are ``llama3.1:8b`` and ``qwen2.5:7b``, both of which support tool
calling. Pull one with ``ollama pull llama3.1:8b``.

Generation is pinned for reproducibility: temperature 0, a fixed seed, no
top-p sampling. Two runs of the same prompt against the same model digest should
agree, and where they do not, the digest and options recorded alongside each
trajectory say what was actually run.

Only the standard library is used to speak to the server, so the package has no
HTTP dependency, and ``transport`` is injectable so the adapter can be tested
without a server.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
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

DEFAULT_HOST: Final[str] = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT: Final[float] = 300.0

#: Models known to support Ollama's tool-calling channel.
TARGET_MODELS: Final[tuple[str, ...]] = ("llama3.1:8b", "qwen2.5:7b")

#: Options sent with every request. Fixed, so runs are comparable.
DETERMINISTIC_OPTIONS: Final[Mapping[str, Any]] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "seed": 0,
    "num_predict": 1024,
}

#: A transport takes an API path and a payload, and returns the decoded reply.
Transport: TypeAlias = Callable[[str, Mapping[str, Any]], Mapping[str, Any]]


class OllamaUnavailableError(RuntimeError):
    """Raised when the local Ollama server cannot be reached."""


class HttpTransport:
    """Minimal JSON-over-HTTP transport for a local Ollama server."""

    def __init__(self, host: str = DEFAULT_HOST, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.host = host.rstrip("/")
        self.timeout = timeout

    def __call__(self, path: str, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        url = f"{self.host}{path}"
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                decoded = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise OllamaUnavailableError(
                f"cannot reach the Ollama server at {self.host}: {exc.reason}. "
                "Start it with `ollama serve`, or set host= to where it runs."
            ) from exc
        except json.JSONDecodeError as exc:
            raise OllamaUnavailableError(
                f"Ollama at {self.host} returned a reply that is not JSON: {exc.msg}"
            ) from exc
        if not isinstance(decoded, Mapping):
            raise OllamaUnavailableError(
                f"Ollama at {self.host} returned {type(decoded).__name__}, expected an object"
            )
        return decoded


def _tool_calls_from_message(message: Mapping[str, Any]) -> tuple[EmittedToolCall, ...]:
    """Read the native tool-calling channel, if the model used it."""
    raw_calls = message.get("tool_calls")
    if not isinstance(raw_calls, list):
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


class OllamaAdapter(ModelAdapter):
    """Run a prompt against a model served by a local Ollama."""

    adapter_name: ClassVar[str] = "ollama"

    def __init__(
        self,
        model: str,
        *,
        host: str = DEFAULT_HOST,
        timeout: float = DEFAULT_TIMEOUT,
        transport: Transport | None = None,
        options: Mapping[str, Any] | None = None,
    ) -> None:
        self.model = model
        self.host = host
        self.options = dict(DETERMINISTIC_OPTIONS if options is None else options)
        self._transport: Transport = (
            transport if transport is not None else HttpTransport(host, timeout)
        )
        self._version: str | None = None

    # -- identity ---------------------------------------------------------- #

    def describe(self) -> ModelDescriptor:
        """Identify the model, including the digest Ollama holds for it.

        The digest is what makes a result reproducible: a tag like
        ``llama3.1:8b`` is repointed upstream over time, a digest is not. When
        the server cannot be reached the version is left empty rather than
        guessed.
        """
        return ModelDescriptor(
            adapter=self.adapter_name,
            name=self.model,
            version=self._resolve_version(),
            options=dict(self.options),
        )

    def _resolve_version(self) -> str:
        if self._version is not None:
            return self._version
        try:
            shown = self._transport("/api/show", {"model": self.model})
        except OllamaUnavailableError:
            self._version = ""
            return self._version
        self._version = _extract_version(shown)
        return self._version

    def is_available(self) -> bool:
        try:
            self._transport("/api/show", {"model": self.model})
        except OllamaUnavailableError:
            return False
        except Exception:
            return False
        return True

    # -- inference --------------------------------------------------------- #

    def generate(self, prompt: Prompt) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": prompt.messages(),
            "stream": False,
            "options": dict(self.options),
        }
        if prompt.tools:
            payload["tools"] = list(prompt.tools)

        reply = self._transport("/api/chat", payload)
        message = reply.get("message")
        message = message if isinstance(message, Mapping) else {}
        text = message.get("content")
        text = text if isinstance(text, str) else ""

        native = _tool_calls_from_message(message)
        recovered = parse_tool_calls_from_text(text)

        return ModelResponse(
            text=text,
            tool_calls=native + recovered,
            descriptor=ModelDescriptor(
                adapter=self.adapter_name,
                name=self.model,
                version=_extract_version(reply) or self._resolve_version(),
                options=dict(self.options),
            ),
            raw=dict(reply),
        )


def _extract_version(payload: Mapping[str, Any]) -> str:
    """Pull the most specific version Ollama offers from a reply."""
    for key in ("digest", "model_digest"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    details = payload.get("details")
    if isinstance(details, Mapping):
        parts = [
            str(details[key])
            for key in ("family", "parameter_size", "quantization_level")
            if isinstance(details.get(key), str)
        ]
        if parts:
            return "-".join(parts)
    return ""
