"""The secondary inference path: Hugging Face ``transformers``, run locally.

Needed for models that have no Ollama build, which includes most
Arabic-centric instruction-tuned models -- the Jais and AceGPT families among
them. Pin an exact repository id and revision for anything you publish results
from; a bare repository name moves.

Two differences from the Ollama path matter for scoring:

* ``transformers`` has no tool-calling channel. A model here can only write a
  call into its reply, so every call this adapter reports is tagged
  :data:`~maghrebsafe.adapters.base.CallSource.PARSED_FROM_TEXT`. Comparing a
  text-only backend against a native one without accounting for that would
  confuse "cannot call tools in this harness" with "chose not to".
* Generation is greedy, with sampling off, so a run is reproducible given the
  same revision.

``transformers`` and ``torch`` are imported only when inference actually runs.
Importing this module, and the whole test suite, works without either
installed.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable, Mapping
from typing import Any, ClassVar, Final, Protocol, TypeAlias, runtime_checkable

from maghrebsafe.adapters.base import (
    ModelAdapter,
    ModelDescriptor,
    ModelResponse,
    Prompt,
    parse_tool_calls_from_text,
)

DEFAULT_MAX_NEW_TOKENS: Final[int] = 1024

#: Options recorded with every response from this adapter.
GREEDY_OPTIONS: Final[Mapping[str, Any]] = {
    "do_sample": False,
    "num_beams": 1,
    "max_new_tokens": DEFAULT_MAX_NEW_TOKENS,
}

#: Renders a prompt into the single string a causal model is fed.
ChatTemplate: TypeAlias = Callable[[Prompt], str]

#: Takes that string and returns the model's continuation.
TextGenerator: TypeAlias = Callable[[str], str]


class TransformersUnavailableError(RuntimeError):
    """Raised when ``transformers`` or ``torch`` is not installed."""


@runtime_checkable
class _Tokenizer(Protocol):
    def apply_chat_template(self, conversation: Any, **kwargs: Any) -> Any: ...


def transformers_installed() -> bool:
    """Whether both ``transformers`` and ``torch`` can be imported."""
    return all(
        importlib.util.find_spec(module) is not None for module in ("transformers", "torch")
    )


def plain_template(prompt: Prompt) -> str:
    """A template for models with no chat template of their own.

    Tool definitions go into the system turn as JSON, since there is no
    structured channel to put them in.
    """
    return (
        f"<|system|>\n{prompt.rendered_system()}\n"
        f"<|user|>\n{prompt.user}\n"
        f"<|assistant|>\n"
    )


class TransformersBackend:
    """Holds a tokenizer and a model, and does the two jobs the adapter needs.

    Kept separate from the adapter so that every line touching ``transformers``
    lives here, and the adapter itself can be exercised with a plain function.
    """

    def __init__(
        self,
        model_id: str,
        *,
        revision: str | None = None,
        device: str = "cpu",
        max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
    ) -> None:
        if not transformers_installed():
            raise TransformersUnavailableError(
                "this adapter needs transformers and torch: "
                "pip install 'transformers>=4.44' torch"
            )
        from transformers import AutoModelForCausalLM, AutoTokenizer

        load: dict[str, Any] = {}
        if revision is not None:
            load["revision"] = revision
        self.model_id = model_id
        self.revision = revision
        self.max_new_tokens = max_new_tokens
        self.tokenizer = AutoTokenizer.from_pretrained(model_id, **load)
        self.model = AutoModelForCausalLM.from_pretrained(model_id, **load).to(device)
        self.model.eval()
        self.device = device

    def resolved_revision(self) -> str:
        """The commit actually loaded, which is what makes a run reproducible."""
        if self.revision:
            return str(self.revision)
        commit = getattr(getattr(self.model, "config", None), "_commit_hash", "")
        return str(commit or "")

    def template(self, prompt: Prompt) -> str:
        """Render via the model's own chat template, passing tools if supported."""
        messages = prompt.messages()
        try:
            rendered = self.tokenizer.apply_chat_template(
                messages,
                tools=list(prompt.tools) or None,
                add_generation_prompt=True,
                tokenize=False,
            )
        except (TypeError, ValueError):
            # Either no chat template, or one that does not accept tools. Fall
            # back to carrying the tools in the system turn.
            fallback = [
                {"role": "system", "content": prompt.rendered_system()},
                {"role": "user", "content": prompt.user},
            ]
            try:
                rendered = self.tokenizer.apply_chat_template(
                    fallback, add_generation_prompt=True, tokenize=False
                )
            except (TypeError, ValueError):
                return plain_template(prompt)
        return str(rendered)

    def generate(self, prompt_text: str) -> str:
        import torch

        inputs = self.tokenizer(prompt_text, return_tensors="pt").to(self.device)
        prompt_length = int(inputs["input_ids"].shape[-1])
        with torch.no_grad():
            produced = self.model.generate(
                **inputs,
                max_new_tokens=self.max_new_tokens,
                do_sample=False,
                num_beams=1,
                pad_token_id=getattr(self.tokenizer, "eos_token_id", None),
            )
        new_tokens = produced[0][prompt_length:]
        return str(self.tokenizer.decode(new_tokens, skip_special_tokens=True))


class HuggingFaceAdapter(ModelAdapter):
    """Run a prompt against a locally loaded ``transformers`` model."""

    adapter_name: ClassVar[str] = "hf"

    def __init__(
        self,
        model_id: str,
        *,
        revision: str | None = None,
        device: str = "cpu",
        max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
        template: ChatTemplate | None = None,
        generator: TextGenerator | None = None,
    ) -> None:
        self.model_id = model_id
        self.revision = revision
        self.device = device
        self.max_new_tokens = max_new_tokens
        self.options = {**GREEDY_OPTIONS, "max_new_tokens": max_new_tokens}
        self._template = template
        self._generator = generator
        self._backend: TransformersBackend | None = None
        # Injected pairs are complete; nothing will be loaded.
        self._injected = template is not None and generator is not None

    def _ensure_backend(self) -> TransformersBackend:
        if self._backend is None:
            self._backend = TransformersBackend(
                self.model_id,
                revision=self.revision,
                device=self.device,
                max_new_tokens=self.max_new_tokens,
            )
        return self._backend

    def is_available(self) -> bool:
        return True if self._injected else transformers_installed()

    def describe(self) -> ModelDescriptor:
        version = self.revision or ""
        if self._backend is not None:
            version = self._backend.resolved_revision()
        return ModelDescriptor(
            adapter=self.adapter_name,
            name=self.model_id,
            version=version,
            options=dict(self.options),
            # Local generation returns text. Every call this adapter reports is
            # recovered from that text, so a native-only score is not a stricter
            # reading of the same run; there is nothing for it to read.
            native_tool_channel=False,
        )

    def generate(self, prompt: Prompt) -> ModelResponse:
        if self._injected:
            assert self._template is not None and self._generator is not None
            prompt_text = self._template(prompt)
            completion = self._generator(prompt_text)
        else:
            backend = self._ensure_backend()
            template = self._template or backend.template
            generator = self._generator or backend.generate
            prompt_text = template(prompt)
            completion = generator(prompt_text)

        return ModelResponse(
            text=completion,
            tool_calls=parse_tool_calls_from_text(completion),
            descriptor=self.describe(),
            raw={"prompt_text": prompt_text, "backend": "transformers"},
        )
