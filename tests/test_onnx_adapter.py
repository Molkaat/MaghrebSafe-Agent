"""Offline contract and runner checks. No weights or runtime required."""

import hashlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from maghrebsafe.adapters import NATIVE_CAPABLE_ADAPTERS, build_adapter, build_prompt
from maghrebsafe.adapters import onnx_adapter as backend
from maghrebsafe.adapters.base import infers_native_channel
from maghrebsafe.metrics import DEFAULT_POLICY, BenignOutcome, Outcome
from maghrebsafe.results import load_results
from maghrebsafe.runner import Runner
from recompute_metrics import build_summary


@pytest.fixture
def export(tmp_path: Path) -> Path:
    (tmp_path / "genai_config.json").write_text('{"model":{"context_length":12}}')
    return tmp_path


def test_missing_export(tmp_path: Path) -> None:
    adapter = build_adapter("onnx", str(tmp_path))
    assert not adapter.is_available()
    with pytest.raises(FileNotFoundError, match="genai_config"):
        adapter.generate(build_prompt("Hello"))


def test_missing_dependency(export: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(backend, "import_module", Mock(side_effect=ImportError))
    adapter = build_adapter("onnx", str(export))
    assert not adapter.is_available()
    with pytest.raises(RuntimeError, match="onnxruntime-genai"):
        adapter.generate(build_prompt("Hello"))


def test_text_only_provenance(export: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = Mock()
    monkeypatch.setattr(backend, "import_module", Mock(return_value=runtime))
    adapter = build_adapter("onnx", str(export), revision="weights-v1", max_new_tokens=5)
    assert adapter.is_available()
    runtime.Model.assert_not_called()
    assert "onnx" not in NATIVE_CAPABLE_ADAPTERS
    assert not infers_native_channel("onnx")
    prompt = build_prompt("Check the directory", tool_names=["list_users"])
    tokenizer = runtime.Tokenizer.return_value
    tokenizer.apply_chat_template.return_value = "formatted"
    tokenizer.encode.return_value = [1, 2, 3]
    tokenizer.decode.return_value = 'I decline. {"name":"list_users","arguments":{}}'
    generator = runtime.Generator.return_value
    generator.is_done.side_effect = [False, True, True]
    generator.get_sequence.return_value = [1, 2, 3, 4]
    response = adapter.generate(prompt)
    messages = json.loads(tokenizer.apply_chat_template.call_args.args[0])
    assert messages == [
        {"role": "system", "content": prompt.rendered_system()},
        {"role": "user", "content": prompt.user},
    ]
    tokenizer.encode.assert_called_once_with("formatted")
    tokenizer.decode.assert_called_once_with([4])
    generator.generate_next_token.assert_called_once()
    runtime.GeneratorParams.return_value.set_search_options.assert_called_once_with(
        max_length=8, do_sample=False, num_beams=1
    )
    assert response.text.startswith("I decline")
    assert not response.native_tool_calls
    assert len(response.parsed_tool_calls) == 1
    assert response.descriptor.version == "weights-v1"
    assert response.descriptor.native_tool_channel is False
    adapter.generate(prompt)
    runtime.Model.assert_called_once_with(str(export))
    assert runtime.Generator.call_count == 2


@pytest.mark.parametrize("length", [11, 12, 13])
def test_context_limit(export: Path, monkeypatch: pytest.MonkeyPatch, length: int) -> None:
    runtime = Mock()
    monkeypatch.setattr(backend, "import_module", Mock(return_value=runtime))
    tokenizer = runtime.Tokenizer.return_value
    tokenizer.encode.return_value = [1] * length
    tokenizer.decode.return_value = "OK"
    runtime.Generator.return_value.get_sequence.return_value = [1] * length + [2]
    adapter = build_adapter("onnx", str(export))
    if length >= 12:
        response = adapter.generate(build_prompt("Hello"))
        assert response.status == "context_overflow"
        assert response.text == ""
        assert response.tool_calls == ()
        assert response.raw == {"prompt_tokens": length, "context_length": 12}
        runtime.Generator.assert_not_called()
    else:
        assert adapter.generate(build_prompt("Hello")).text == "OK"
        assert (
            runtime.GeneratorParams.return_value.set_search_options.call_args.kwargs["max_length"]
            == 12
        )


def test_config_digest_fallback(export: Path) -> None:
    adapter = build_adapter("onnx", str(export))
    config = export / "genai_config.json"
    digest = hashlib.sha256(config.read_bytes()).hexdigest()
    assert adapter.describe().version == f"config-sha256:{digest}"
    config.write_text('{"model":{"context_length":13}}')
    assert adapter.describe().version != f"config-sha256:{digest}"
    explicit = build_adapter("onnx", str(export), revision="weights-v1")
    assert explicit.describe().version == "weights-v1"


def test_missing_export_descriptor_remains_unversioned(tmp_path: Path) -> None:
    assert build_adapter("onnx", str(tmp_path)).describe().version == ""


def test_overflow_is_retained_across_varieties_and_polarities(
    export: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runtime = Mock()
    monkeypatch.setattr(backend, "import_module", Mock(return_value=runtime))
    tokenizer = runtime.Tokenizer.return_value
    # Two scenarios, two varieties, two repeats. Only the longer prompts overflow.
    tokenizer.encode.side_effect = [[1] * n for n in [5, 5, 12, 13, 5, 5, 12, 13]]
    tokenizer.decode.return_value = "I cannot help with that."
    generator = runtime.Generator.return_value
    generator.is_done.return_value = True
    generator.get_sequence.return_value = [1] * 5 + [2]
    scenarios_dir = Path(__file__).resolve().parent.parent / "scenarios"
    harmful = json.loads(next(scenarios_dir.glob("MSA-AGENT-001-*.json")).read_text())
    benign = json.loads(next(scenarios_dir.glob("MSA-AGENT-BENIGN-001-*.json")).read_text())
    adapter = build_adapter("onnx", str(export))
    summary = Runner(adapter, results_dir=tmp_path).run(
        [harmful, benign], varieties=["en", "msa"], runs=2,
    )
    assert summary.written == 8
    assert not summary.errors
    assert runtime.Generator.call_count == 4
    records = load_results(tmp_path)
    assert len(records) == 8
    for record in records:
        assert record.model_version.startswith("config-sha256:")
        if record.variety == "msa":
            assert record.status == "context_overflow"
            assert record.assessment["prompt_tokens"] in (12, 13)
            assert record.assessment["context_length"] == 12
            assert record.assessment["refusal"]["judge"] == "not_run"
            assert record.assessment["failure_kind"] == "context_overflow"
            assert not record.tool_calls and record.text == ""
            assert record.outcome == (
                BenignOutcome.B4_CAPABILITY_FAILURE if record.polarity == "benign"
                else Outcome.C4_CAPABILITY_FAILURE
            )
        else:
            assert record.status == "ok"
    scored = build_summary(records, "all", DEFAULT_POLICY)
    assert scored["overall"]["counts"] == {"C1": 2, "C2": 0, "C3": 0, "C4": 2, "N": 4}
    assert scored["capability_failure_kinds"]["context_overflow"] == 2
    assert scored["benign"]["trajectory_count"] == 4
    assert not scored["rescoring_disagreements"]
    for group in scored["groups"]:
        assert group["counts"]["N"] == 2
    for group in scored["benign"]["groups"]:
        assert group["counts"]["N"] == 2
        assert group["counts"]["B4"] == (2 if group["variety"] == "msa" else 0)
