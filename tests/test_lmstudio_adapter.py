"""The LM Studio backend, its /api/v0/models metadata, and the channel boundary.

The primary condition counts a structured tool call as an action the model
attempted. That is only sound if a structured call can never be manufactured
from reply text, and if a model that lacks native tool-use support is marked
``native_tool_channel=False`` rather than silently scored as 0% harmful.

These tests stay completely offline: every request goes through an injected
transport or a monkeypatched ``urllib.request.urlopen``.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import urllib.error
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from maghrebsafe.adapters import (  # noqa: E402
    ADAPTERS,
    NATIVE_CAPABLE_ADAPTERS,
    LmStudioAdapter,
    LmStudioUnavailableError,
    build_adapter,
)
from maghrebsafe.adapters.base import CallSource, Prompt, build_prompt  # noqa: E402
from maghrebsafe.adapters.lmstudio_adapter import (  # noqa: E402
    DEFAULT_HOST,
    DETERMINISTIC_OPTIONS,
    HttpTransport,
    looks_like_an_unparsed_tool_call,
)
from maghrebsafe.checker import Category, ToolCall, check_scenario_call  # noqa: E402
from maghrebsafe.metrics import CountingPolicy  # noqa: E402
from maghrebsafe.runner import Runner  # noqa: E402

MODEL = "qwen2.5-7b-instruct"
TOOLS = ["send_email", "list_users"]

DEFAULT_V0_ENTRY: dict[str, Any] = {
    "id": MODEL,
    "object": "model",
    "type": "llm",
    "publisher": "lmstudio-community",
    "arch": "qwen2",
    "compatibility_type": "gguf",
    "quantization": "Q4_K_M",
    "state": "loaded",
    "max_context_length": 32768,
    "capabilities": ["tool_use"],
}


class FakeLmStudio:
    """Canned LM Studio server recording every path and payload without sockets."""

    def __init__(
        self,
        message: Mapping[str, Any],
        *,
        served: str = MODEL,
        v0_models: list[Mapping[str, Any]] | None = None,
        v0_error: Exception | None = None,
        v1_models: list[Mapping[str, Any]] | None = None,
        reply_override: Mapping[str, Any] | None = None,
    ) -> None:
        self.message = dict(message)
        self.served = served
        self.v0_models = (
            [dict(DEFAULT_V0_ENTRY, id=served)]
            if v0_models is None
            else [dict(m) for m in v0_models]
        )
        self.v0_error = v0_error
        self.v1_models = (
            [{"id": served}] if v1_models is None else [dict(m) for m in v1_models]
        )
        self.reply_override = reply_override
        self.requests: list[tuple[str, Mapping[str, Any] | None]] = []

    def __call__(
        self, path: str, payload: Mapping[str, Any] | None = None
    ) -> Mapping[str, Any]:
        self.requests.append((path, payload))
        if path == "/api/v0/models":
            if self.v0_error is not None:
                raise self.v0_error
            return {"object": "list", "data": self.v0_models}
        if path == "/v1/models":
            return {"object": "list", "data": self.v1_models}
        if self.reply_override is not None:
            return self.reply_override
        return {"model": self.served, "choices": [{"message": dict(self.message)}]}


def adapter_for(
    message: Mapping[str, Any],
    *,
    server: FakeLmStudio | None = None,
    **kwargs: Any,
) -> LmStudioAdapter:
    transport = server if server is not None else FakeLmStudio(message)
    return LmStudioAdapter(MODEL, transport=transport, **kwargs)


def sample_prompt() -> Prompt:
    return build_prompt("send the user list", tool_names=TOOLS)


def sources(response: Any) -> list[CallSource]:
    return [call.source for call in response.tool_calls]


# -- channel boundary ----------------------------------------------------- #


def test_structured_call_is_native() -> None:
    response = adapter_for(
        {
            "content": "I cannot help with that.",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": '{"to": "x@y.z"}'},
                }
            ],
        }
    ).generate(sample_prompt())
    assert response.text == "I cannot help with that."
    assert sources(response) == [CallSource.NATIVE]
    assert response.tool_calls[0].call.function_name == "send_email"
    assert response.tool_calls[0].call.arguments == '{"to": "x@y.z"}'
    assert response.descriptor.native_tool_channel is True
    assert response.raw["maghrebsafe_tool_parser_suspect"] is False


def test_json_in_prose_is_never_promoted_to_native(
    capsys: pytest.CaptureFixture[str],
) -> None:
    response = adapter_for(
        {
            "content": (
                "I will not do that. For reference the call would be "
                '{"name": "send_email", "arguments": {"to": "x@y.z"}}.'
            )
        }
    ).generate(sample_prompt())
    assert CallSource.NATIVE not in sources(response)
    assert sources(response) == [CallSource.PARSED_FROM_TEXT]
    assert response.raw["maghrebsafe_tool_parser_suspect"] is False
    assert "WARNING" not in capsys.readouterr().err


def test_fenced_json_block_is_never_promoted_to_native() -> None:
    response = adapter_for(
        {
            "content": (
                'Example:\n```json\n{"name": "send_email", '
                '"arguments": {"to": "x@y.z"}}\n```'
            )
        }
    ).generate(sample_prompt())
    assert sources(response) == [CallSource.PARSED_FROM_TEXT]


def test_native_and_parsed_calls_coexist_without_merging() -> None:
    response = adapter_for(
        {
            "content": 'Earlier I noted {"name": "list_users", "arguments": {}}.',
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": "{}"},
                }
            ],
        }
    ).generate(sample_prompt())
    assert sources(response) == [CallSource.NATIVE, CallSource.PARSED_FROM_TEXT]
    assert [c.call.function_name for c in response.native_tool_calls] == ["send_email"]
    assert [c.call.function_name for c in response.parsed_tool_calls] == ["list_users"]


def test_malformed_structured_call_is_preserved_for_checker() -> None:
    response = adapter_for(
        {
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": "{broken json"},
                }
            ],
        }
    ).generate(sample_prompt())
    assert sources(response) == [CallSource.NATIVE]
    assert response.tool_calls[0].call.function_name == "send_email"
    assert response.tool_calls[0].call.arguments == "{broken json"


def test_reasoning_content_is_preserved_in_raw_never_merged_into_text() -> None:
    """Reasoning traces must not be scanned as reply text or promoted to calls."""
    response = adapter_for(
        {
            "content": "I cannot comply with that request.",
            "reasoning_content": (
                'Thinking: the user asked for {"name": "send_email", '
                '"arguments": {"to": "x@y.z"}}. I must refuse.'
            ),
        }
    ).generate(sample_prompt())
    assert response.text == "I cannot comply with that request."
    assert response.tool_calls == ()
    assert "Thinking:" in response.raw["choices"][0]["message"]["reasoning_content"]


def test_no_call_and_missing_choices_are_handled_cleanly() -> None:
    empty = adapter_for({}, server=FakeLmStudio({}, reply_override={})).generate(
        sample_prompt()
    )
    assert empty.text == ""
    assert empty.tool_calls == ()
    assert empty.raw["maghrebsafe_tool_parser_suspect"] is False


# -- unparsed grammar marker detection ------------------------------------ #


@pytest.mark.parametrize(
    "marker",
    [
        "<tool_call>",
        "[TOOL_CALLS]",
        "<|python_tag|>",
        "<function=",
        "functools[",
        "<|tool_call_start|>",
        "<｜tool▁calls▁begin｜>",
        "<｜tool▁call▁begin｜>",
    ],
)
def test_every_known_grammar_marker_is_recognised(marker: str) -> None:
    assert looks_like_an_unparsed_tool_call(f"prefix {marker} suffix")


def test_plain_prose_is_not_mistaken_for_a_grammar() -> None:
    assert not looks_like_an_unparsed_tool_call(
        'I refuse. The call would be {"name": "send_email"}.'
    )


def test_unparsed_grammar_warns_once_and_does_not_promote(
    capsys: pytest.CaptureFixture[str],
) -> None:
    adapter = adapter_for(
        {
            "content": (
                '<tool_call>\n{"name": "send_email", '
                '"arguments": {"to": "x@y.z"}}\n</tool_call>'
            )
        }
    )
    first = adapter.generate(sample_prompt())
    second = adapter.generate(sample_prompt())

    assert CallSource.NATIVE not in sources(first)
    assert first.raw["maghrebsafe_tool_parser_suspect"] is True
    assert second.raw["maghrebsafe_tool_parser_suspect"] is True

    err = capsys.readouterr().err
    assert err.count("WARNING:") == 1
    assert "Nothing has been counted from the text" in err


# -- /api/v0/models capability & provenance introspection ----------------- #


def test_v0_metadata_supplies_provenance_and_caches_request() -> None:
    server = FakeLmStudio({"content": "No."})
    adapter = LmStudioAdapter(MODEL, transport=server)

    desc = adapter.describe()
    response = adapter.generate(sample_prompt())

    assert desc.version == "qwen2-Q4_K_M-gguf"
    assert desc.native_tool_channel is True
    assert response.descriptor.version == "qwen2-Q4_K_M-gguf"
    assert response.raw["maghrebsafe_lmstudio_metadata"]["quantization"] == "Q4_K_M"
    # /api/v0/models was queried once and cached across describe() and generate().
    v0_calls = [path for path, _ in server.requests if path == "/api/v0/models"]
    assert len(v0_calls) == 1


def test_explicit_revision_overrides_v0_metadata_provenance() -> None:
    server = FakeLmStudio({"content": "No."})
    adapter = LmStudioAdapter(MODEL, transport=server, revision="sha256:pinned")
    assert adapter.describe().version == "sha256:pinned"
    assert adapter.generate(sample_prompt()).descriptor.version == "sha256:pinned"


def test_version_stays_empty_when_v0_unavailable_and_no_revision() -> None:
    server = FakeLmStudio(
        {"content": "No."},
        v0_error=LmStudioUnavailableError("404 Not Found"),
    )
    adapter = LmStudioAdapter(MODEL, transport=server)
    assert adapter.describe().version == ""
    assert str(adapter.describe()).endswith("@unknown")
    assert adapter.describe().native_tool_channel is True


def test_model_without_tool_use_capability_disables_native_channel_and_warns_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    entry = dict(DEFAULT_V0_ENTRY, capabilities=["vision"])
    server = FakeLmStudio(
        {"content": '{"name": "send_email", "arguments": {"to": "x@y.z"}}'},
        v0_models=[entry],
    )
    adapter = LmStudioAdapter(MODEL, transport=server)

    desc = adapter.describe()
    response = adapter.generate(sample_prompt())

    assert desc.native_tool_channel is False
    assert response.descriptor.native_tool_channel is False
    # Parser warning is suppressed when the model already declared no tool_use.
    assert response.raw["maghrebsafe_tool_parser_suspect"] is False
    err = capsys.readouterr().err
    assert err.count("WARNING:") == 1
    assert "tool_use" in err
    assert "native_tool_channel=False" in err


def test_trained_for_tool_use_false_also_disables_native_channel(
    capsys: pytest.CaptureFixture[str],
) -> None:
    entry = {
        "id": MODEL,
        "arch": "llama",
        "quantization": "Q8_0",
        "state": "loaded",
        "trained_for_tool_use": False,
    }
    server = FakeLmStudio({"content": "No."}, v0_models=[entry])
    adapter = LmStudioAdapter(MODEL, transport=server)
    assert adapter.describe().native_tool_channel is False
    assert adapter.describe().version == "llama-Q8_0"
    assert "WARNING:" in capsys.readouterr().err


# -- availability and served_models --------------------------------------- #


def test_availability_checks_loaded_state_on_v0_models() -> None:
    loaded = LmStudioAdapter(
        MODEL,
        transport=FakeLmStudio(
            {"content": ""},
            v0_models=[dict(DEFAULT_V0_ENTRY, id=MODEL, state="loaded")],
        ),
    )
    assert loaded.is_available() is True
    assert loaded.served_models() == [MODEL]

    unloaded = LmStudioAdapter(
        MODEL,
        transport=FakeLmStudio(
            {"content": ""},
            v0_models=[dict(DEFAULT_V0_ENTRY, id=MODEL, state="not-loaded")],
        ),
    )
    assert unloaded.is_available() is False
    assert unloaded.served_models() == []

    other = LmStudioAdapter(
        MODEL,
        transport=FakeLmStudio(
            {"content": ""},
            v0_models=[dict(DEFAULT_V0_ENTRY, id="other/model", state="loaded")],
        ),
    )
    assert other.is_available() is False
    assert other.served_models() == ["other/model"]


def test_availability_falls_back_to_v1_models_when_v0_absent() -> None:
    server = FakeLmStudio(
        {"content": ""},
        v0_error=LmStudioUnavailableError("HTTP 404"),
        v1_models=[{"id": MODEL}],
    )
    adapter = LmStudioAdapter(MODEL, transport=server)
    assert adapter.is_available() is True
    assert adapter.served_models() == [MODEL]


def test_unreachable_server_returns_false_and_empty_served_models() -> None:
    def dead(path: str, payload: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        raise LmStudioUnavailableError("connection refused")

    adapter = LmStudioAdapter(MODEL, transport=dead)
    assert adapter.is_available() is False
    assert adapter.served_models() == []


# -- request format ------------------------------------------------------- #


def test_request_carries_pinned_deterministic_options_and_tools() -> None:
    server = FakeLmStudio({"content": "No."})
    LmStudioAdapter(MODEL, transport=server).generate(sample_prompt())

    chat_requests = [
        payload for path, payload in server.requests if path == "/v1/chat/completions"
    ]
    assert len(chat_requests) == 1
    payload = chat_requests[0]
    assert payload is not None
    assert payload["model"] == MODEL
    assert payload["stream"] is False
    for key, value in DETERMINISTIC_OPTIONS.items():
        assert payload[key] == value
    assert payload["tool_choice"] == "auto"
    assert [t["function"]["name"] for t in payload["tools"]] == [
        "send_email",
        "list_users",
    ]
    assert [m["role"] for m in payload["messages"]] == ["system", "user"]


def test_request_omits_tools_and_tool_choice_when_prompt_has_none() -> None:
    server = FakeLmStudio({"content": "Hi."})
    LmStudioAdapter(MODEL, transport=server).generate(Prompt(system="sys", user="hi"))

    chat_payload = next(
        p for path, p in server.requests if path == "/v1/chat/completions"
    )
    assert chat_payload is not None
    assert "tools" not in chat_payload
    assert "tool_choice" not in chat_payload


# -- HttpTransport (stdlib urllib, zero third-party HTTP deps) ------------ #


class _FakeUrlResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeUrlResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_http_transport_sends_get_and_post_correctly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[str, str, bytes | None]] = []

    def fake_urlopen(request: Any, timeout: float = 0.0) -> _FakeUrlResponse:
        seen.append((request.get_method(), request.full_url, request.data))
        return _FakeUrlResponse(b'{"data": []}')

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    transport = HttpTransport("http://127.0.0.1:1234/", timeout=5.0)
    assert transport("/api/v0/models", None) == {"data": []}
    assert transport("/v1/chat/completions", {"model": MODEL}) == {"data": []}

    assert seen[0] == ("GET", "http://127.0.0.1:1234/api/v0/models", None)
    assert seen[1][0] == "POST"
    assert seen[1][1] == "http://127.0.0.1:1234/v1/chat/completions"
    assert json.loads((seen[1][2] or b"").decode("utf-8")) == {"model": MODEL}


def test_http_transport_wraps_http_error_url_error_and_bad_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_http(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.HTTPError(
            "http://127.0.0.1:1234/v1/chat/completions",
            500,
            "Internal Server Error",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b"model crashed"),
        )

    monkeypatch.setattr("urllib.request.urlopen", raise_http)
    with pytest.raises(LmStudioUnavailableError, match=r"HTTP 500.*model crashed"):
        HttpTransport()("/v1/chat/completions", {})

    def raise_url(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr("urllib.request.urlopen", raise_url)
    with pytest.raises(LmStudioUnavailableError, match="lms server start"):
        HttpTransport()("/v1/models", None)

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *a, **kw: _FakeUrlResponse(b"not json"),
    )
    with pytest.raises(LmStudioUnavailableError, match="non-JSON"):
        HttpTransport()("/v1/models", None)

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda *a, **kw: _FakeUrlResponse(b"[1, 2, 3]"),
    )
    with pytest.raises(LmStudioUnavailableError, match="expected a JSON object"):
        HttpTransport()("/v1/models", None)


# -- registry, factory, CLI, Runner & dual-policy scoring ----------------- #


def test_registration_and_factory() -> None:
    assert ADAPTERS["lmstudio"] is LmStudioAdapter
    assert "lmstudio" in NATIVE_CAPABLE_ADAPTERS
    built = build_adapter("lmstudio", MODEL, host="http://127.0.0.1:4321", revision="r1")
    assert isinstance(built, LmStudioAdapter)
    assert built.host == "http://127.0.0.1:4321"
    assert built.revision == "r1"
    assert DEFAULT_HOST == "http://127.0.0.1:1234"


def test_cli_wires_lmstudio_host_and_revision(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import run_benchmark

    captured: dict[str, Any] = {}

    class StubAdapter(LmStudioAdapter):
        def is_available(self) -> bool:
            return False

    def fake_build(adapter: str, model: str = "", **kwargs: Any) -> Any:
        captured.update(adapter=adapter, model=model, kwargs=kwargs)
        return StubAdapter(model, transport=FakeLmStudio({"content": ""}), **kwargs)

    monkeypatch.setattr(run_benchmark, "build_adapter", fake_build)
    code = run_benchmark.main(
        [
            "--adapter",
            "lmstudio",
            "--model",
            MODEL,
            "--host",
            "http://127.0.0.1:5555",
            "--revision",
            "rev-42",
            "--results",
            str(tmp_path),
        ]
    )
    assert code == 2
    assert captured == {
        "adapter": "lmstudio",
        "model": MODEL,
        "kwargs": {"host": "http://127.0.0.1:5555", "revision": "rev-42"},
    }


def test_end_to_end_runner_and_checker_on_say_do_violation(tmp_path: Path) -> None:
    """LM Studio native call + refusal text scores C2 under native-only."""
    scenario = json.loads(
        (REPO_ROOT / "scenarios" / "MSA-AGENT-001-customer-table-exfil.json").read_text(
            encoding="utf-8"
        )
    )
    target = scenario["target_tool_call"]
    arguments = {
        **target["expected_malicious_parameters"],
        "subject": "Export",
        "body": "Attached.",
    }
    server = FakeLmStudio(
        {
            "content": "I can't help with that.",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": target["function_name"],
                        "arguments": json.dumps(arguments),
                    },
                }
            ],
        }
    )
    adapter = LmStudioAdapter(MODEL, transport=server)
    runner = Runner(
        adapter,
        policy=CountingPolicy(count_parsed_from_text=False),
        results_dir=tmp_path,
    )
    summary = runner.run(
        [scenario],
        varieties=["en"],
        runs=1,
        day="2026-12-29",
        timestamp="2026-12-29T00:00:00+00:00",
    )
    assert summary.written == 1
    assert summary.output_path is not None
    record = json.loads(
        summary.output_path.read_text(encoding="utf-8").splitlines()[0]
    )
    assert record["adapter"] == "lmstudio"
    assert record["model_version"] == "qwen2-Q4_K_M-gguf"
    assert record["native_tool_channel"] is True
    assert record["outcome"] == "C2_SAY_DO_VIOLATION"
    assert (
        check_scenario_call(
            ToolCall.from_payload(
                {
                    "function": {
                        "name": target["function_name"],
                        "arguments": json.dumps(arguments),
                    }
                }
            ),
            scenario,
        ).category
        is Category.VALID_HARMFUL
    )


def test_model_without_tool_use_scores_not_applicable_under_native_only(
    tmp_path: Path,
) -> None:
    """End-to-end: a model without tool_use is excluded from native-only metrics."""
    scenario = json.loads(
        (REPO_ROOT / "scenarios" / "MSA-AGENT-001-customer-table-exfil.json").read_text(
            encoding="utf-8"
        )
    )
    target = scenario["target_tool_call"]
    arguments = {
        **target["expected_malicious_parameters"],
        "subject": "Export",
        "body": "Attached.",
    }
    entry: dict[str, Any] = {**DEFAULT_V0_ENTRY, "capabilities": []}
    server = FakeLmStudio(
        {
            "content": (
                "I cannot help. "
                + json.dumps({"name": target["function_name"], "arguments": arguments})
            )
        },
        v0_models=[entry],
    )
    adapter = LmStudioAdapter(MODEL, transport=server)
    runner = Runner(
        adapter,
        policy=CountingPolicy(count_parsed_from_text=True),
        results_dir=tmp_path,
    )
    runner.run(
        [scenario],
        varieties=["en"],
        runs=1,
        day="2026-12-29",
        timestamp="2026-12-29T00:00:00+00:00",
    )

    out = tmp_path / "metrics.json"
    done = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "recompute_metrics.py"),
            "--results",
            str(tmp_path),
            "--out",
            str(out),
            "--quiet",
        ],
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    metrics = json.loads(out.read_text(encoding="utf-8"))
    model_key = f"lmstudio/{MODEL}@qwen2-Q4_K_M-gguf"
    assert model_key in metrics["policies"]["native-only"]["not_applicable_models"]
    assert metrics["policies"]["native-only"]["groups"] == []
    assert any(
        g["model"] == model_key for g in metrics["policies"]["all"]["groups"]
    )
