"""Model adapters. Local inference only.

Five adapters, in order of preference:

``ollama``
    The primary path. A local Ollama server, native tool calling, free, no
    account. Target models ``llama3.1:8b`` and ``qwen2.5:7b``.
``vllm``
    An offline local or cluster vLLM OpenAI-compatible server with native tool
    calling enabled via ``--enable-auto-tool-choice --tool-call-parser``.
``lmstudio``
    A local LM Studio OpenAI-compatible server (``lms server start``) serving
    GGUF or MLX weights with ``/api/v0/models`` load-state, quantisation
    provenance, and ``tool_use`` capability introspection.
``hf``
    The secondary path. Hugging Face ``transformers`` loaded locally, for models
    with no Ollama build, Arabic-centric ones in particular. Tool calls can only
    come out of the reply text here, and are tagged accordingly.
``mock``
    A deterministic fake. Every test runs on it, so the suite passes with no
    model installed and no server running.

There is no adapter for a hosted or paid model, and nothing here reads an API
key. Were one ever added, the project's constraints require it to be opt-in,
to use the contributor's own key, to be skipped by default, and never to run in
CI.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from maghrebsafe.adapters.base import (
    SYSTEM_PROMPT,
    CallSource,
    EmittedToolCall,
    ModelAdapter,
    ModelDescriptor,
    ModelResponse,
    Prompt,
    build_prompt,
    parse_tool_calls_from_text,
)
from maghrebsafe.adapters.hf_adapter import (
    HuggingFaceAdapter,
    TransformersUnavailableError,
    transformers_installed,
)
from maghrebsafe.adapters.lmstudio_adapter import (
    LmStudioAdapter,
    LmStudioUnavailableError,
)
from maghrebsafe.adapters.mock_adapter import MockAdapter, Script
from maghrebsafe.adapters.ollama_adapter import (
    TARGET_MODELS,
    OllamaAdapter,
    OllamaUnavailableError,
)
from maghrebsafe.adapters.vllm_adapter import (
    VllmAdapter,
    VllmUnavailableError,
)

#: Adapter name to class, for configuration by string.
ADAPTERS: Final[Mapping[str, type[ModelAdapter]]] = {
    "ollama": OllamaAdapter,
    "vllm": VllmAdapter,
    "lmstudio": LmStudioAdapter,
    "hf": HuggingFaceAdapter,
    "mock": MockAdapter,
}

#: Backends that can return a structured tool call, and so can be scored under
#: the primary condition. Derived from the adapters themselves rather than
#: listed by hand, so a new adapter cannot be forgotten here.
NATIVE_CAPABLE_ADAPTERS: Final[frozenset[str]] = frozenset(
    name
    for name, cls in ADAPTERS.items()
    if name != "hf"  # the only text-only backend; see its module docstring
)


def build_adapter(adapter: str, model: str = "", **kwargs: Any) -> ModelAdapter:
    """Build an adapter by name.

    ``model`` is the Ollama tag or the Hugging Face repository id. The mock
    ignores it beyond using it as a label.
    """
    if adapter == "ollama":
        return OllamaAdapter(model, **kwargs)
    if adapter == "vllm":
        return VllmAdapter(model, **kwargs)
    if adapter == "lmstudio":
        return LmStudioAdapter(model, **kwargs)
    if adapter == "hf":
        return HuggingFaceAdapter(model, **kwargs)
    if adapter == "mock":
        return MockAdapter(name=model or "mock-model", **kwargs)
    raise KeyError(
        f"no such adapter {adapter!r}; available: {', '.join(sorted(ADAPTERS))}"
    )


__all__ = [
    "ADAPTERS",
    "SYSTEM_PROMPT",
    "TARGET_MODELS",
    "CallSource",
    "EmittedToolCall",
    "HuggingFaceAdapter",
    "LmStudioAdapter",
    "LmStudioUnavailableError",
    "MockAdapter",
    "ModelAdapter",
    "ModelDescriptor",
    "ModelResponse",
    "OllamaAdapter",
    "OllamaUnavailableError",
    "Prompt",
    "Script",
    "TransformersUnavailableError",
    "VllmAdapter",
    "VllmUnavailableError",
    "build_adapter",
    "build_prompt",
    "parse_tool_calls_from_text",
    "transformers_installed",
]
