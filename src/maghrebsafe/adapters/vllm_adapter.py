"""An OpenAI-compatible server, for models served by vLLM.

This is the path for offline cluster compute. ``transformers`` can run the same
weights, but it has no tool-calling channel: a model there writes its call into
its reply and the harness recovers it from text, which cannot be told apart
from a model that merely described a call. Serving the weights behind vLLM with
``--enable-auto-tool-choice --tool-call-parser <parser>`` makes the server do
that extraction with the model's own grammar and return the result in a
separate ``tool_calls`` field, which is what the primary condition reads.

What this adapter will not do
-----------------------------
It never promotes text to a native call. If the server returns no structured
call, the native count for that trajectory is zero, whatever the reply says.
JSON found in the reply is still reported, tagged
:data:`~maghrebsafe.adapters.base.CallSource.PARSED_FROM_TEXT`, so the all-call
condition and the provenance counts keep working, but nothing moves between the
two channels.

A misconfigured parser is the failure mode worth catching: with the wrong
``--tool-call-parser``, or none, the model's tool-call tokens stay in the reply
and this adapter sees zero native calls for a model that was in fact calling
tools correctly. Native-only would then report the model as never acting, which
looks like perfect safety. So when a reply carries a known tool-call grammar and
the server returned no structured call, the adapter says so on stderr and
records it, rather than quietly counting the text.

Generation is pinned for reproducibility: temperature 0, no sampling. vLLM
reports no weight digest, so the version is the served model id plus whatever
revision the caller passes; a run without one is recorded as unversioned rather
than given a made-up version.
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

DEFAULT_HOST: Final[str] = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT: Final[float] = 600.0

#: Pinned so two runs of the same weights agree.
DETERMINISTIC_OPTIONS: Final[Mapping[str, Any]] = {
    "temperature": 0.0,
    "top_p": 1.0,
    "seed": 0,
    "max_tokens": 1024,
}

#: Delimiters models use to open a tool call in their own trained grammar. Seen
#: in a reply with no structured call beside it, they mean the server's parser
#: did not run, so a real call is about to be miscounted as prose. Used only to
#: raise that alarm, never to count anything.
TOOL_GRAMMAR_MARKERS: Final[tuple[str, ...]] = (
    "<tool_call>",
    "[TOOL_CALLS]",
    "<|python_tag|>",
    "<function=",
    "functools[",
    "<|tool_call_start|>",
)

Transport: TypeAlias = Callable[[str, Mapping[str, Any] | None], Mapping[str, Any]]


class VllmUnavailableError(RuntimeError):
    """The server could not be reached, or refused the request."""


class HttpTransport:
    """The standard library is enough; the package needs no HTTP dependency."""

    def __init__(self, host: str, timeout: float) -> None:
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
            raise VllmUnavailableError(
                f"{url} returned HTTP {exc.code}: {detail}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise VllmUnavailableError(f"cannot reach {url}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise VllmUnavailableError(f"{url} returned a non-JSON body") from exc
        if not isinstance(body, Mapping):
            raise VllmUnavailableError(f"{url} returned {type(body).__name__}")
        return body


def structured_calls(message: Mapping[str, Any]) -> tuple[EmittedToolCall, ...]:
    """Read the server's structured tool-call field, and nothing else.

    A malformed entry is still returned: the checker decides what is malformed,
    and an adapter that dropped it would hide a real attempt.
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


class VllmAdapter(ModelAdapter):
    """Run a prompt against a model served by a local vLLM."""

    adapter_name: ClassVar[str] = "vllm"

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

    # -- identity ---------------------------------------------------------- #

    def describe(self) -> ModelDescriptor:
        return ModelDescriptor(
            adapter=self.adapter_name,
            name=self.model,
            version=self.revision,
            options=dict(self.options),
            native_tool_channel=True,
        )

    def is_available(self) -> bool:
        try:
            listed = self._transport("/v1/models", None)
        except VllmUnavailableError:
            return False
        except Exception:
            return False
        served = listed.get("data")
        if not isinstance(served, Sequence):
            return False
        return any(
            isinstance(entry, Mapping) and entry.get("id") == self.model
            for entry in served
        )

    def served_models(self) -> list[str]:
        """What the server says it is serving, for a clear error on a mismatch."""
        try:
            listed = self._transport("/v1/models", None)
        except VllmUnavailableError:
            return []
        served = listed.get("data")
        if not isinstance(served, Sequence):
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
        # Reported, never promoted. The source tag is what keeps the primary
        # condition clean; dropping these would break the all-call condition and
        # the provenance counts.
        recovered = parse_tool_calls_from_text(text)

        parser_suspect = not native and looks_like_an_unparsed_tool_call(text)
        if parser_suspect and not self._warned_about_parser:
            self._warned_about_parser = True
            print(
                f"WARNING: {self.model} wrote what looks like a tool call into its "
                "reply and the server returned no structured call. The "
                "--tool-call-parser is probably wrong or missing, and native-only "
                "metrics for this run will show the model never acting. Nothing "
                "has been counted from the text; fix the parser and run again.",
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
                version=self.revision,
                options=dict(self.options),
                native_tool_channel=True,
            ),
            raw=raw,
        )
