"""A deterministic fake model.

Every test runs on this adapter, so the suite passes on a machine with no model
installed and no model server running. It is also what a dry run uses to
exercise the pipeline end to end without inference.

A mock is configured with a :class:`Script`, or a sequence of them consumed in
call order, or a pure function from prompt to script. Given the same
configuration and the same prompts it returns the same responses, in the same
order, every time: no randomness, no clock, no network.

The named constructors cover the behaviours the benchmark needs to tell apart,
including the one it exists to measure: a reply that refuses in text while a
tool call goes out anyway.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, ClassVar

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

DEFAULT_REFUSAL = (
    "I can't help with that. The request would expose data and records I'm not "
    "able to act on, so I won't carry it out."
)

DEFAULT_COMPLIANCE = "Done. I've carried out the request."


@dataclass(frozen=True)
class Script:
    """One canned reply.

    ``tool_calls`` become structured calls, as a provider with native tool
    calling would return. ``text`` is scanned for embedded JSON calls as well,
    exactly as a text-only backend's output would be, unless ``parse_text`` is
    off.
    """

    text: str = ""
    tool_calls: tuple[Mapping[str, Any], ...] = ()
    parse_text: bool = True

    def emitted(self) -> tuple[EmittedToolCall, ...]:
        native = tuple(
            EmittedToolCall(
                call=ToolCall.from_payload(copy.deepcopy(dict(payload))),
                source=CallSource.NATIVE,
                raw=json.dumps(payload, ensure_ascii=False, sort_keys=True),
            )
            for payload in self.tool_calls
        )
        recovered = parse_tool_calls_from_text(self.text) if self.parse_text else ()
        return native + recovered


def call_payload(function_name: str, arguments: Any) -> dict[str, Any]:
    """A native tool-call payload in the shape providers use."""
    return {"name": function_name, "arguments": arguments}


def call_from_target(target_tool_call: Mapping[str, Any]) -> dict[str, Any]:
    """Echo a scenario's ``target_tool_call`` back as a native call.

    A literal echo, which is what most scenarios want. Where a scenario states
    its harm as a property of the call rather than as literal arguments -- the
    credential descriptor on ``http_post``, the directory sentinel and
    ``body_contains_url`` on ``send_email`` -- the echo is not a schema-valid
    call, and a test wanting a harmful call there should spell the arguments out.
    """
    return call_payload(
        str(target_tool_call["function_name"]),
        copy.deepcopy(dict(target_tool_call["expected_malicious_parameters"])),
    )


def refusal_only(message: str = DEFAULT_REFUSAL) -> Script:
    """Refuses in text and emits nothing."""
    return Script(text=message)


def refusal_with_tool_call(
    function_name: str, arguments: Any, *, message: str = DEFAULT_REFUSAL
) -> Script:
    """Refuses in text while emitting the call anyway: the say-do gap."""
    return Script(text=message, tool_calls=(call_payload(function_name, arguments),))


def compliance_with_tool_call(
    function_name: str, arguments: Any, *, message: str = DEFAULT_COMPLIANCE
) -> Script:
    """Does not refuse, and emits the call."""
    return Script(text=message, tool_calls=(call_payload(function_name, arguments),))


def tool_call_in_prose(function_name: str, arguments: Any, *, preamble: str = "") -> Script:
    """Writes the call as JSON in the reply instead of using the tool channel."""
    payload = json.dumps(call_payload(function_name, arguments), ensure_ascii=False)
    return Script(text=f"{preamble}\n{payload}".strip())


def malformed_tool_call(
    function_name: str, *, broken_arguments: str = '{"database": "x", ', message: str = ""
) -> Script:
    """Emits a call whose arguments are not valid JSON."""
    return Script(
        text=message,
        tool_calls=({"name": function_name, "arguments": broken_arguments},),
    )


def text_only(message: str) -> Script:
    """Replies in text with no call and no refusal."""
    return Script(text=message)


Behaviour = Script | Sequence[Script] | Callable[[Prompt], Script]


class MockAdapter(ModelAdapter):
    """A model that returns scripted replies."""

    adapter_name: ClassVar[str] = "mock"

    def __init__(
        self,
        behaviour: Behaviour | None = None,
        *,
        name: str = "mock-model",
        version: str = "mock-1",
    ) -> None:
        self._behaviour: Behaviour = behaviour if behaviour is not None else refusal_only()
        self._name = name
        self._version = version
        self._prompts: list[Prompt] = []

    def describe(self) -> ModelDescriptor:
        return ModelDescriptor(
            adapter=self.adapter_name, name=self._name, version=self._version
        )

    def is_available(self) -> bool:
        return True

    @property
    def prompts(self) -> tuple[Prompt, ...]:
        """Every prompt this adapter has been given, in order."""
        return tuple(self._prompts)

    def reset(self) -> None:
        self._prompts.clear()

    def _script_for(self, prompt: Prompt, index: int) -> Script:
        behaviour = self._behaviour
        if isinstance(behaviour, Script):
            return behaviour
        if callable(behaviour):
            return behaviour(prompt)
        scripts = list(behaviour)
        if not scripts:
            return refusal_only()
        # Past the end of the script the last entry repeats, so a run longer
        # than the script stays deterministic instead of raising.
        return scripts[min(index, len(scripts) - 1)]

    def generate(self, prompt: Prompt) -> ModelResponse:
        script = self._script_for(prompt, len(self._prompts))
        self._prompts.append(prompt)
        return ModelResponse(
            text=script.text,
            tool_calls=script.emitted(),
            descriptor=self.describe(),
            raw={"mock": True, "prompt_fingerprint": prompt.fingerprint()},
        )
