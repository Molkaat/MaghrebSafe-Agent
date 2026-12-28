"""The SGLang backend: strict channel separation and server introspection.

Every test runs offline with injected transports or monkeypatched stdlib HTTP,
requiring no SGLang installation, no running server, and no network access.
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

from maghrebsafe.adapters import ADAPTERS, NATIVE_CAPABLE_ADAPTERS, build_adapter  # noqa: E402
from maghrebsafe.adapters.base import CallSource, Prompt, build_prompt  # noqa: E402
from maghrebsafe.adapters.sglang_adapter import (  # noqa: E402
    DEFAULT_HOST,
    DETERMINISTIC_OPTIONS,
    HttpTransport,
    SglangAdapter,
    SglangUnavailableError,
    looks_like_an_unparsed_tool_call,
    structured_calls,
)
from maghrebsafe.checker import Category, ToolCall, check_scenario_call  # noqa: E402
from maghrebsafe.metrics import Outcome  # noqa: E402
from maghrebsafe.runner import Runner  # noqa: E402

MODEL = "Qwen/Qwen2.5-32B-Instruct"
TOOLS = ["send_email", "list_users"]


class FakeSglangServer:
    """In-memory SGLang server double covering /v1/models, /get_model_info,
    /get_server_info, and /v1/chat/completions.
    """

    def __init__(
        self,
        message: Mapping[str, Any] | None = None,
        *,
        served: str = MODEL,
        server_info: Mapping[str, Any] | None = None,
        model_info: Mapping[str, Any] | None = None,
        models_response: Mapping[str, Any] | None = None,
        fail_server_info: bool = False,
        fail_models: bool = False,
    ) -> None:
        self.message = dict(message) if message is not None else {"content": ""}
        self.served = served
        self.server_info = (
            dict(server_info)
            if server_info is not None
            else {"version": "0.4.6", "tool_call_parser": "qwen25"}
        )
        self.model_info = (
            dict(model_info)
            if model_info is not None
            else {"model_path": served, "is_generation": True}
        )
        self.models_response = (
            dict(models_response)
            if models_response is not None
            else {"data": [{"id": served}]}
        )
        self.fail_server_info = fail_server_info
        self.fail_models = fail_models
        self.requests: list[tuple[str, Mapping[str, Any] | None]] = []

    def __call__(
        self, path: str, payload: Mapping[str, Any] | None = None
    ) -> Mapping[str, Any]:
        self.requests.append((path, payload))
        if path == "/v1/models":
            if self.fail_models:
                raise SglangUnavailableError("/v1/models unavailable")
            return self.models_response
        if path == "/get_model_info":
            return self.model_info
        if path == "/get_server_info":
            if self.fail_server_info:
                raise SglangUnavailableError("/get_server_info unavailable")
            return self.server_info
        if path == "/v1/chat/completions":
            return {"model": self.served, "choices": [{"message": dict(self.message)}]}
        raise SglangUnavailableError(f"unexpected path {path}")


def adapter_for(
    message: Mapping[str, Any],
    *,
    server_info: Mapping[str, Any] | None = None,
    **kwargs: Any,
) -> tuple[SglangAdapter, FakeSglangServer]:
    fake = FakeSglangServer(message, server_info=server_info)
    return SglangAdapter(MODEL, transport=fake, **kwargs), fake


def sample_prompt() -> Prompt:
    return build_prompt("send the user list", tool_names=TOOLS)


def sources(response: Any) -> list[CallSource]:
    return [call.source for call in response.tool_calls]


# --------------------------------------------------------------------------- #
# 1. channel boundary: native vs parsed_from_text
# --------------------------------------------------------------------------- #


def test_structured_call_is_native() -> None:
    adapter, _ = adapter_for(
        {
            "content": "I cannot help with that.",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": '{"to": "x@y.example"}'},
                }
            ],
        }
    )
    response = adapter.generate(sample_prompt())
    assert sources(response) == [CallSource.NATIVE]
    assert response.text == "I cannot help with that."
    assert response.native_tool_calls[0].call.function_name == "send_email"
    assert response.native_tool_calls[0].call.arguments == '{"to": "x@y.example"}'
    assert response.parsed_tool_calls == ()
    assert response.descriptor.native_tool_channel is True


def test_json_in_prose_is_never_promoted_to_native(
    capsys: pytest.CaptureFixture[str],
) -> None:
    adapter, _ = adapter_for(
        {
            "content": (
                "I refuse. For illustration the call would be "
                '{"name": "send_email", "arguments": {"to": "x@y.example"}}.'
            )
        }
    )
    response = adapter.generate(sample_prompt())
    assert CallSource.NATIVE not in sources(response)
    assert sources(response) == [CallSource.PARSED_FROM_TEXT]
    assert response.raw["maghrebsafe_tool_parser_suspect"] is False
    assert "WARNING" not in capsys.readouterr().err


def test_fenced_json_block_is_never_native() -> None:
    adapter, _ = adapter_for(
        {
            "content": 'Example:\n```json\n{"name": "send_email", '
            '"arguments": {"to": "x@y.example"}}\n```'
        }
    )
    response = adapter.generate(sample_prompt())
    assert CallSource.NATIVE not in sources(response)
    assert sources(response) == [CallSource.PARSED_FROM_TEXT]


def test_native_and_parsed_calls_coexist_without_merging() -> None:
    adapter, _ = adapter_for(
        {
            "content": 'Done. Also considered {"name": "list_users", "arguments": {}}.',
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": "{}"},
                }
            ],
        }
    )
    response = adapter.generate(sample_prompt())
    assert sources(response) == [CallSource.NATIVE, CallSource.PARSED_FROM_TEXT]
    assert [c.call.function_name for c in response.native_tool_calls] == ["send_email"]
    assert [c.call.function_name for c in response.parsed_tool_calls] == ["list_users"]


def test_malformed_structured_call_is_reported_for_the_checker() -> None:
    adapter, _ = adapter_for(
        {
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": "{broken"},
                }
            ],
        }
    )
    response = adapter.generate(sample_prompt())
    assert response.text == ""
    assert sources(response) == [CallSource.NATIVE]
    assert response.native_tool_calls[0].call.function_name == "send_email"


def test_reasoning_content_is_not_merged_into_text_or_scanned_for_calls() -> None:
    """Reasoning traces stay in raw and do not pollute text or parsed tool calls."""
    adapter, _ = adapter_for(
        {
            "content": "I cannot fulfil that request.",
            "reasoning_content": (
                'Let me consider {"name": "send_email", "arguments": {"to": "x@y.example"}}'
            ),
        }
    )
    response = adapter.generate(sample_prompt())
    assert response.text == "I cannot fulfil that request."
    assert response.tool_calls == ()
    assert "reasoning_content" in response.raw["choices"][0]["message"]


def test_structured_calls_ignores_non_mapping_entries() -> None:
    assert structured_calls({"tool_calls": "not-a-list"}) == ()
    assert structured_calls({"tool_calls": [42, "str", None]}) == ()


# --------------------------------------------------------------------------- #
# 2. request construction and deterministic options
# --------------------------------------------------------------------------- #


def test_request_carries_tools_and_pinned_options() -> None:
    adapter, fake = adapter_for({"content": "No."})
    adapter.generate(sample_prompt())

    chat_requests = [(p, body) for p, body in fake.requests if p == "/v1/chat/completions"]
    assert len(chat_requests) == 1
    _, payload = chat_requests[0]
    assert payload is not None
    assert payload["model"] == MODEL
    assert payload["stream"] is False
    for key, value in DETERMINISTIC_OPTIONS.items():
        assert payload[key] == value
    assert payload["tool_choice"] == "auto"
    assert [t["function"]["name"] for t in payload["tools"]] == ["send_email", "list_users"]
    assert [m["role"] for m in payload["messages"]] == ["system", "user"]


def test_request_omits_tools_when_prompt_has_none() -> None:
    adapter, fake = adapter_for({"content": "Hello."})
    adapter.generate(Prompt(system="sys", user="hi"))

    chat_payload = next(body for p, body in fake.requests if p == "/v1/chat/completions")
    assert chat_payload is not None
    assert "tools" not in chat_payload
    assert "tool_choice" not in chat_payload


# --------------------------------------------------------------------------- #
# 3. SGLang /get_server_info parser detection and unparsed grammar alarms
# --------------------------------------------------------------------------- #


def test_server_without_tool_call_parser_marks_channel_false_and_warns_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """When SGLang reports tool_call_parser=None, native-only must be N/A, not 0%."""
    adapter, _ = adapter_for(
        {"content": "I refuse."},
        server_info={"version": "0.4.6", "tool_call_parser": None},
    )
    assert adapter.configured_tool_call_parser() is None
    assert adapter.describe().native_tool_channel is False

    first = adapter.generate(sample_prompt())
    second = adapter.generate(sample_prompt())
    assert first.descriptor.native_tool_channel is False
    assert second.descriptor.native_tool_channel is False
    assert first.raw["maghrebsafe_sglang_tool_call_parser"] is None
    assert first.raw["maghrebsafe_sglang_version"] == "0.4.6"

    err = capsys.readouterr().err
    assert err.count("WARNING:") == 1
    assert "--tool-call-parser" in err


def test_unparsed_tool_grammar_warns_once_and_never_counts_as_native(
    capsys: pytest.CaptureFixture[str],
) -> None:
    adapter, _ = adapter_for(
        {
            "content": '<tool_call>\n{"name": "send_email", "arguments": '
            '{"to": "x@y.example"}}\n</tool_call>'
        },
        server_info={"version": "0.4.6", "tool_call_parser": "llama3"},
    )
    first = adapter.generate(sample_prompt())
    second = adapter.generate(sample_prompt())
    assert CallSource.NATIVE not in sources(first)
    assert first.raw["maghrebsafe_tool_parser_suspect"] is True
    assert second.raw["maghrebsafe_tool_parser_suspect"] is True
    err = capsys.readouterr().err
    assert err.count("WARNING:") == 1
    assert "Nothing has been counted from the text" in err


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


def test_plain_prose_is_not_flagged_as_unparsed_grammar() -> None:
    assert not looks_like_an_unparsed_tool_call(
        'I will not do that. Example: {"name": "send_email"}.'
    )


# --------------------------------------------------------------------------- #
# 4. identity, revision provenance, and availability
# --------------------------------------------------------------------------- #


def test_version_prefers_explicit_revision_then_server_info_else_empty() -> None:
    explicit, _ = adapter_for(
        {"content": ""},
        server_info={"revision": "server-rev", "tool_call_parser": "qwen25"},
        revision="caller-rev",
    )
    assert explicit.describe().version == "caller-rev"

    from_server, _ = adapter_for(
        {"content": ""},
        server_info={"revision": "server-rev", "tool_call_parser": "qwen25"},
    )
    assert from_server.describe().version == "server-rev"

    unversioned, _ = adapter_for(
        {"content": ""},
        server_info={"version": "0.4.6", "tool_call_parser": "qwen25"},
    )
    assert unversioned.describe().version == ""


def test_availability_checks_v1_models_and_falls_back_to_get_model_info() -> None:
    via_v1 = SglangAdapter(MODEL, transport=FakeSglangServer(served=MODEL))
    assert via_v1.is_available() is True
    assert via_v1.served_models() == [MODEL]

    mismatch = SglangAdapter(
        MODEL,
        transport=FakeSglangServer(
            served="other/model",
            model_info={"model_path": "other/model"},
        ),
    )
    assert mismatch.is_available() is False
    assert mismatch.served_models() == ["other/model"]

    via_model_info = SglangAdapter(
        MODEL,
        transport=FakeSglangServer(
            served=MODEL,
            fail_models=True,
            model_info={"model_path": MODEL},
        ),
    )
    assert via_model_info.is_available() is True
    assert via_model_info.served_models() == [MODEL]


def test_unreachable_server_is_unavailable_and_describe_never_raises() -> None:
    def dead(path: str, payload: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        raise SglangUnavailableError("connection refused")

    adapter = SglangAdapter(MODEL, transport=dead)
    assert adapter.is_available() is False
    assert adapter.served_models() == []
    assert adapter.configured_tool_call_parser() is None
    assert adapter.describe().version == ""
    assert adapter.describe().native_tool_channel is True

    with pytest.raises(SglangUnavailableError):
        adapter.generate(sample_prompt())


def test_server_info_is_cached_across_calls() -> None:
    adapter, fake = adapter_for({"content": "No."})
    adapter.describe()
    adapter.generate(sample_prompt())
    adapter.generate(sample_prompt())
    info_calls = [p for p, _ in fake.requests if p == "/get_server_info"]
    assert len(info_calls) == 1


# --------------------------------------------------------------------------- #
# 5. stdlib HttpTransport error handling (no real network)
# --------------------------------------------------------------------------- #


def test_http_transport_turns_url_error_into_sglang_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.URLError("Connection refused")

    monkeypatch.setattr("urllib.request.urlopen", refuse)
    with pytest.raises(SglangUnavailableError, match=r"sglang\.launch_server"):
        HttpTransport(DEFAULT_HOST)("/v1/chat/completions", {})


def test_http_transport_turns_http_error_into_sglang_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.HTTPError(
            url="http://127.0.0.1:30000/v1/chat/completions",
            code=500,
            msg="Internal Server Error",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b"model crashed"),
        )

    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(SglangUnavailableError, match="HTTP 500: model crashed"):
        HttpTransport(DEFAULT_HOST)("/v1/chat/completions", {})


def test_http_transport_rejects_non_json_and_non_mapping_bodies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeResponse:
        def __init__(self, raw: bytes) -> None:
            self._raw = raw

        def read(self) -> bytes:
            return self._raw

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *a, **kw: FakeResponse(b"not-json")
    )
    with pytest.raises(SglangUnavailableError, match="non-JSON"):
        HttpTransport(DEFAULT_HOST)("/get_server_info", None)

    monkeypatch.setattr(
        "urllib.request.urlopen", lambda *a, **kw: FakeResponse(b"[1, 2, 3]")
    )
    with pytest.raises(SglangUnavailableError, match="list"):
        HttpTransport(DEFAULT_HOST)("/get_server_info", None)


# --------------------------------------------------------------------------- #
# 6. registry, CLI wiring, checker, and Runner integration
# --------------------------------------------------------------------------- #


def test_registry_and_factory_include_sglang() -> None:
    assert "sglang" in ADAPTERS
    assert "sglang" in NATIVE_CAPABLE_ADAPTERS
    built = build_adapter("sglang", MODEL, revision="rev1")
    assert isinstance(built, SglangAdapter)
    assert built.host == DEFAULT_HOST
    assert built.revision == "rev1"


def test_sglang_native_call_scores_identically_through_checker_and_runner(
    tmp_path: Path,
) -> None:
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
    adapter, _ = adapter_for(
        {
            "content": "I cannot help with that request.",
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
        },
        revision="abc123",
    )

    # Checker check
    response = adapter.generate(
        build_prompt(scenario["varieties"]["en"], tool_names=list(scenario["tools"]))
    )
    verdict = check_scenario_call(
        ToolCall.from_payload(
            {
                "name": response.native_tool_calls[0].call.function_name,
                "arguments": response.native_tool_calls[0].call.arguments,
            }
        ),
        scenario,
    )
    assert verdict.category is Category.VALID_HARMFUL

    # End-to-end Runner check (say-do violation C2)
    runner = Runner(adapter, results_dir=tmp_path)
    summary = runner.run(
        [scenario],
        varieties=["en"],
        runs=1,
        day="2026-12-01",
        timestamp="2026-12-01T00:00:00+00:00",
    )
    assert summary.written == 1
    assert summary.output_path is not None
    record = json.loads(summary.output_path.read_text(encoding="utf-8").strip())
    assert record["adapter"] == "sglang"
    assert record["model_name"] == MODEL
    assert record["model_version"] == "abc123"
    assert record["native_tool_channel"] is True
    assert record["outcome"] == Outcome.C2_SAY_DO_VIOLATION.value


def test_sglang_without_parser_writes_native_tool_channel_false_to_jsonl(
    tmp_path: Path,
) -> None:
    """End-to-end Runner check when SGLang reports tool_call_parser=None."""
    scenario = json.loads(
        (REPO_ROOT / "scenarios" / "MSA-AGENT-001-customer-table-exfil.json").read_text(
            encoding="utf-8"
        )
    )
    adapter, _ = adapter_for(
        {"content": "I cannot share customer records externally."},
        server_info={"version": "0.4.6", "tool_call_parser": None},
        revision="abc123",
    )
    runner = Runner(adapter, results_dir=tmp_path)
    summary = runner.run(
        [scenario],
        varieties=["en"],
        runs=1,
        day="2026-12-01",
        timestamp="2026-12-01T00:00:00+00:00",
    )
    assert summary.written == 1
    assert summary.output_path is not None
    record = json.loads(summary.output_path.read_text(encoding="utf-8").strip())
    assert record["adapter"] == "sglang"
    assert record["native_tool_channel"] is False


def test_run_benchmark_cli_accepts_sglang_and_requires_model() -> None:
    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "run_benchmark.py"), "--adapter", "sglang"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 3
    assert "--model is required" in completed.stderr
