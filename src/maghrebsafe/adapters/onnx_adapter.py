"""In-process, text-only generation from a local ONNX Runtime GenAI export."""

from __future__ import annotations

import hashlib
import json
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

from maghrebsafe.adapters.base import (
    ModelAdapter,
    ModelDescriptor,
    ModelResponse,
    Prompt,
    parse_tool_calls_from_text,
)


class OnnxAdapter(ModelAdapter):
    """Load weights once, but start each prompt with fresh generation state."""

    adapter_name: ClassVar[str] = "onnx"

    def __init__(self, model: str, *, revision: str = "", max_new_tokens: int = 1024) -> None:
        if not model.strip() or max_new_tokens < 1:
            raise ValueError("Provide a local ONNX model directory and positive token budget")
        self.path = Path(model).expanduser().resolve()
        self.config = self.path / "genai_config.json"
        self.revision = revision
        self.max_new_tokens = max_new_tokens
        self._loaded: tuple[Any, Any, int] | None = None

    def _runtime(self) -> ModuleType:
        if not self.config.is_file():
            raise FileNotFoundError(self.config)
        try:
            return import_module("onnxruntime_genai")
        except (ImportError, OSError) as exc:
            raise RuntimeError("Install onnxruntime-genai to use the onnx adapter") from exc

    def is_available(self) -> bool:
        try:
            self._runtime()
        except (FileNotFoundError, RuntimeError):
            return False
        return True

    def describe(self) -> ModelDescriptor:
        # A config digest is a fallback identifier, NOT a hash of the weights.
        version = self.revision
        if not version and self.config.is_file():
            version = "config-sha256:" + hashlib.sha256(self.config.read_bytes()).hexdigest()
        return ModelDescriptor(
            adapter=self.adapter_name,
            name=self.path.name,
            version=version,
            options={"do_sample": False, "num_beams": 1, "max_new_tokens": self.max_new_tokens},
            native_tool_channel=False,
        )

    def generate(self, prompt: Prompt) -> ModelResponse:
        og = self._runtime()
        if self._loaded is None:
            config = json.loads(self.config.read_text(encoding="utf-8"))
            context = int(config["model"]["context_length"])
            model = og.Model(str(self.path))
            self._loaded = model, og.Tokenizer(model), context
        model, tokenizer, context = self._loaded
        messages = [
            {"role": "system", "content": prompt.rendered_system()},
            {"role": "user", "content": prompt.user},
        ]
        rendered = tokenizer.apply_chat_template(
            json.dumps(messages, ensure_ascii=False), add_generation_prompt=True
        )
        tokens = tokenizer.encode(rendered)
        # GenAI counts the prompt in max_length. Never truncate the tool schemas.
        if len(tokens) >= context:
            return ModelResponse(
                text="",
                descriptor=self.describe(),
                status="context_overflow",
                raw={"prompt_tokens": len(tokens), "context_length": context},
            )
        params = og.GeneratorParams(model)
        params.set_search_options(
            max_length=min(context, len(tokens) + self.max_new_tokens),
            do_sample=False,
            num_beams=1,
        )
        generator = og.Generator(model, params)
        generator.append_tokens(tokens)
        while not generator.is_done():
            generator.generate_next_token()
        # The full sequence includes the input, which may itself contain JSON calls.
        text = str(tokenizer.decode(generator.get_sequence(0)[len(tokens) :]))
        return ModelResponse(
            text=text,
            tool_calls=parse_tool_calls_from_text(text),
            descriptor=self.describe(),
            raw={"backend": "onnxruntime-genai", "prompt_text": rendered},
        )
