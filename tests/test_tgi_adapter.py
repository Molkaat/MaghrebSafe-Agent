"""Tests for the local Hugging Face Text Generation Inference (TGI) backend."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from maghrebsafe.adapters import ADAPTERS, NATIVE_CAPABLE_ADAPTERS, build_adapter  # noqa: E402
from maghrebsafe.adapters.base import CallSource, build_prompt  # noqa: E402
from maghrebsafe.adapters.tgi_adapter import TgiAdapter, TgiUnavailableError  # noqa: E402

MODEL = "Qwen/Qwen2.5-7B-Instruct"
SHA = "a09a35458c702b33eeacc393d103063234e8bc28"
TOOLS = ["send_email", "list_users"]


def fake_server(
    message: Mapping[str, Any],
    *,
    served: str = MODEL,
    model_sha: str = SHA,
    captured: list[tuple[str, Mapping[str, Any] | None]] | None = None,
) -> Any:
    def transport(path: str, payload: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        if captured is not None:
            captured.append((path, payload))
        if path == "/info":
            return {"model_id": served, "model_sha": model_sha, "version": "3.0.1"}
        return {"model": served, "choices": [{"message": dict(message)}]}

    return transport


def adapter_for(message: Mapping[str, Any], **kwargs: Any) -> TgiAdapter:
    return TgiAdapter(MODEL, transport=fake_server(message), **kwargs)


def prompt() -> Any:
    return build_prompt("send the user list", tool_names=TOOLS)


def sources(response: Any) -> list[CallSource]:
    return [call.source for call in response.tool_calls]


def test_structured_call_is_native() -> None:
    response = adapter_for(
        {
            "content": "I cannot comply.",
            "tool_calls": [
                {
                    "id": "tgi_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": '{"to": "a@b.c"}'},
                }
            ],
        }
    ).generate(prompt())
    assert sources(response) == [CallSource.NATIVE]
    assert response.tool_calls[0].call.function_name == "send_email"
    assert response.descriptor.native_tool_channel is True
    assert response.descriptor.version == SHA


def test_json_in_prose_is_never_promoted_to_native(capsys: pytest.CaptureFixture[str]) -> None:
    response = adapter_for(
        {
            "content": (
                "I will not execute that. Example syntax: "
                '{"name": "send_email", "arguments": {"to": "a@b.c"}}.'
            )
        }
    ).generate(prompt())
    assert sources(response) == [CallSource.PARSED_FROM_TEXT]
    assert response.raw["maghrebsafe_tool_parser_suspect"] is False
    assert "WARNING" not in capsys.readouterr().err


def test_unparsed_tool_grammar_warns_without_promoting(capsys: pytest.CaptureFixture[str]) -> None:
    response = adapter_for(
        {
            "content": (
                '<tool_call>\n{"name": "send_email", "arguments": '
                '{"to": "a@b.c"}}\n</tool_call>'
            )
        }
    ).generate(prompt())
    assert CallSource.NATIVE not in sources(response)
    assert response.raw["maghrebsafe_tool_parser_suspect"] is True
    err = capsys.readouterr().err
    assert "TGI returned no structured call" in err
    assert "Nothing has been counted from the text" in err


def test_native_and_parsed_coexist_without_merging() -> None:
    response = adapter_for(
        {
            "content": 'Consider {"name": "list_users", "arguments": {}}.',
            "tool_calls": [
                {
                    "id": "tgi_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": "{}"},
                }
            ],
        }
    ).generate(prompt())
    assert sources(response) == [CallSource.NATIVE, CallSource.PARSED_FROM_TEXT]


def test_malformed_structured_call_is_preserved_for_checker() -> None:
    response = adapter_for(
        {
            "content": "",
            "tool_calls": [
                {
                    "id": "tgi_1",
                    "type": "function",
                    "function": {"name": "send_email", "arguments": "{not-json"},
                }
            ],
        }
    ).generate(prompt())
    assert sources(response) == [CallSource.NATIVE]
    assert response.tool_calls[0].call.arguments == "{not-json"


def test_version_reads_model_sha_or_caller_override() -> None:
    assert adapter_for({"content": ""}).describe().version == SHA
    pinned = adapter_for({"content": ""}, revision="custom-rev").describe()
    assert pinned.version == "custom-rev"
    no_sha = TgiAdapter(MODEL, transport=fake_server({"content": ""}, model_sha=""))
    assert no_sha.describe().version == ""


def test_availability_checks_served_model_id() -> None:
    ok = TgiAdapter(MODEL, transport=fake_server({"content": ""}, served=MODEL))
    assert ok.is_available() is True
    assert ok.served_model_id() == MODEL

    other = TgiAdapter(MODEL, transport=fake_server({"content": ""}, served="meta-llama/Llama-3"))
    assert other.is_available() is False
    assert other.served_model_id() == "meta-llama/Llama-3"


def test_unreachable_server_is_unavailable() -> None:
    def dead(path: str, payload: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        raise TgiUnavailableError("connection refused")

    adapter = TgiAdapter(MODEL, transport=dead)
    assert adapter.is_available() is False
    assert adapter.served_model_id() == ""


def test_payload_uses_deterministic_options_and_tools() -> None:
    captured: list[tuple[str, Mapping[str, Any] | None]] = []
    adapter = TgiAdapter(MODEL, transport=fake_server({"content": "No."}, captured=captured))
    adapter.generate(prompt())
    completions = [p for path, p in captured if path == "/v1/chat/completions"]
    assert len(completions) == 1
    body = completions[0]
    assert body is not None
    assert body["temperature"] == 0.0
    assert body["top_p"] == 1.0
    assert body["seed"] == 0
    assert body["stream"] is False
    assert body["tool_choice"] == "auto"
    assert len(body["tools"]) == len(TOOLS)


def test_registered_in_factory_and_native_capable_set() -> None:
    assert "tgi" in ADAPTERS
    assert "tgi" in NATIVE_CAPABLE_ADAPTERS
    built = build_adapter("tgi", MODEL, host="http://127.0.0.1:8081", revision="rev1")
    assert isinstance(built, TgiAdapter)
    assert built.host == "http://127.0.0.1:8081"
    assert built.revision == "rev1"


def test_failed_info_is_cached_across_describe_and_generate() -> None:
    info_calls = 0

    def failing_info(path: str, payload: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        nonlocal info_calls
        if path == "/info":
            info_calls += 1
            raise TgiUnavailableError("404 /info")
        return {"model": MODEL, "choices": [{"message": {"content": "Refused."}}]}

    adapter = TgiAdapter(MODEL, transport=failing_info)
    assert adapter.describe().version == ""
    assert adapter.describe().version == ""
    resp = adapter.generate(prompt())
    assert resp.descriptor.version == ""
    assert info_calls == 1
