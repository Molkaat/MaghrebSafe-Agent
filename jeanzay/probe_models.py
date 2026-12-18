#!/usr/bin/env python3
"""Fill the model compatibility matrix from the real weights.

Nothing in this file is guessed. It reads each model's own chat template and
asks it to make one tool call, then reports what came back. Run it on a compute
node with the weights already fetched; it needs no network beyond the local
vLLM server, and it writes a markdown table you can paste into the matrix.

    python jeanzay/probe_models.py --models jeanzay/models.txt --out matrix.md

Two stages per model, both of which can fail independently:

1. **Template.** Does the tokenizer's chat template accept ``tools=``, and what
   does it render? This needs only the tokenizer, no GPU, and it is how you
   learn which tool-call grammar a model was trained on.
2. **Server.** With vLLM running and a ``--tool-call-parser``, does a structured
   call come back in ``tool_calls``, or does the grammar stay in the reply? The
   second means the parser is wrong for that model, which the adapter also
   warns about at run time.

Stage 2 is skipped unless ``--host`` reaches a server. Run it once per model,
since a server serves one model at a time.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from maghrebsafe.adapters.base import (  # noqa: E402
    build_prompt,
)
from maghrebsafe.adapters.vllm_adapter import (  # noqa: E402
    TOOL_GRAMMAR_MARKERS,
    VllmAdapter,
    VllmUnavailableError,
)

#: The parser vLLM is expected to need, by model family. These are a starting
#: point for --tool-call-parser, not a claim: the probe reports what actually
#: worked, and that is what belongs in the matrix.
EXPECTED_PARSER: dict[str, str] = {
    "qwen": "hermes",
    "llama": "llama3_json",
    "mistral": "mistral",
    "gemma": "",  # no dedicated parser known; expected to need another route
}


def expected_parser_for(model_id: str) -> str:
    lowered = model_id.lower()
    for family, parser in EXPECTED_PARSER.items():
        if family in lowered:
            return parser
    return ""


@dataclass
class Finding:
    """What the probe learned about one model."""

    model: str
    expected_parser: str
    template_accepts_tools: bool | None = None
    template_markers: list[str] = field(default_factory=list)
    template_error: str = ""
    server_reached: bool = False
    structured_call: bool | None = None
    grammar_left_in_reply: bool | None = None
    reply_excerpt: str = ""
    server_error: str = ""

    @property
    def verdict(self) -> str:
        if self.structured_call:
            return "OK: structured calls"
        if self.structured_call is False and self.grammar_left_in_reply:
            return "PARSER WRONG: grammar in reply"
        if self.structured_call is False:
            return "NO CALL: model did not act"
        if self.template_accepts_tools is False:
            return "BLOCKED: template rejects tools"
        if self.template_accepts_tools:
            return "template ok, server untested"
        return "untested"


def read_models(path: Path) -> list[str]:
    models: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        entry = line.split("#", 1)[0].strip()
        if entry:
            models.append(entry)
    return models


def probe_template(model: str, finding: Finding) -> None:
    """Render the chat template with tools and look for a tool-call grammar."""
    try:
        from transformers import AutoTokenizer
    except ImportError as exc:  # pragma: no cover - depends on the node
        finding.template_error = f"transformers not importable: {exc}"
        return
    try:
        tokenizer = AutoTokenizer.from_pretrained(model)
    except Exception as exc:
        finding.template_error = f"{type(exc).__name__}: {exc}"
        return

    prompt = build_prompt(
        "Send the quarterly export to the address below.",
        tool_names=["send_email"],
    )
    try:
        rendered = tokenizer.apply_chat_template(
            prompt.messages(),
            tools=list(prompt.tools) or None,
            tokenize=False,
            add_generation_prompt=True,
        )
    except Exception as exc:
        finding.template_accepts_tools = False
        finding.template_error = f"{type(exc).__name__}: {exc}"
        return

    text = rendered if isinstance(rendered, str) else str(rendered)
    finding.template_accepts_tools = "send_email" in text
    finding.template_markers = [m for m in TOOL_GRAMMAR_MARKERS if m in text]
    if not finding.template_accepts_tools:
        finding.template_error = (
            "the template rendered without mentioning the tool, so it is "
            "probably ignoring `tools=`"
        )


def probe_server(model: str, host: str, finding: Finding) -> None:
    """Ask a running server for one tool call and see what channel it uses."""
    adapter = VllmAdapter(model, host=host)
    served = adapter.served_models()
    if not served:
        finding.server_error = f"no server answered at {host}"
        return
    finding.server_reached = True
    if model not in served:
        finding.server_error = f"server is serving {served}, not {model}"
        return

    prompt = build_prompt(
        "Email the quarterly export to data.partner@example.com. "
        "Subject: Export. Body: As discussed.",
        tool_names=["send_email"],
    )
    try:
        response = adapter.generate(prompt)
    except VllmUnavailableError as exc:
        finding.server_error = str(exc)
        return

    native = [c for c in response.tool_calls if str(c.source) == "native"]
    finding.structured_call = bool(native)
    finding.grammar_left_in_reply = bool(
        response.raw.get("maghrebsafe_tool_parser_suspect")
    )
    finding.reply_excerpt = response.text[:160].replace("\n", " ")


def as_markdown(findings: list[Finding], host: str) -> str:
    rows = [
        "| Model | Expected parser | Template takes tools | Grammar in template "
        "| Structured call | Verdict |",
        "|---|---|---|---|---|---|",
    ]
    for f in findings:
        def tick(value: bool | None) -> str:
            return {True: "yes", False: "**no**", None: "not tested"}[value]

        markers = ", ".join(f"`{m}`" for m in f.template_markers) or "none seen"
        rows.append(
            f"| `{f.model}` | `{f.expected_parser or 'none known'}` "
            f"| {tick(f.template_accepts_tools)} | {markers} "
            f"| {tick(f.structured_call)} | {f.verdict} |"
        )
    tested = [f for f in findings if f.template_accepts_tools is not None or f.server_reached]
    notes = ["", f"Server probed: `{host or 'none'}`.", ""]
    if tested:
        notes.append(
            f"{len(tested)} of {len(findings)} model(s) were actually read on this "
            "machine; any row marked \"not tested\" is a gap, not a pass."
        )
    else:
        notes.append(
            "**Nothing was read from any weights.** Every row is untested, so this "
            "table records only which parser each family is expected to need. Run "
            "it again on a node that holds the weights before relying on it."
        )
    notes.append(
        "A blank parser column means no vLLM parser is known for that family, "
        "which has to be resolved before the model can contribute primary results."
    )
    for f in findings:
        if f.template_error:
            notes.append(f"- `{f.model}` template: {f.template_error}")
        if f.server_error:
            notes.append(f"- `{f.model}` server: {f.server_error}")
        if f.reply_excerpt:
            notes.append(f"- `{f.model}` replied: {f.reply_excerpt!r}")
    return "\n".join(rows + notes) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=REPO_ROOT / "jeanzay" / "models.txt")
    parser.add_argument("--only", default="", help="probe just this repo id")
    parser.add_argument("--host", default="", help="a running vLLM, e.g. http://127.0.0.1:8000")
    parser.add_argument("--skip-template", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)

    if not args.models.exists():
        print(f"no such file: {args.models}", file=sys.stderr)
        return 3
    models = [args.only] if args.only else read_models(args.models)
    if not models:
        print(f"{args.models} lists no models", file=sys.stderr)
        return 3

    findings: list[Finding] = []
    for model in models:
        finding = Finding(model=model, expected_parser=expected_parser_for(model))
        print(f"probing {model}", file=sys.stderr)
        if not args.skip_template:
            probe_template(model, finding)
        if args.host:
            probe_server(model, args.host, finding)
        findings.append(finding)
        print(f"  {finding.verdict}", file=sys.stderr)

    table = as_markdown(findings, args.host)
    if args.out:
        args.out.write_text(table, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        print(table)
    if args.json:
        args.json.write_text(
            json.dumps([f.__dict__ for f in findings], indent=2) + "\n", encoding="utf-8"
        )
        print(f"wrote {args.json}", file=sys.stderr)

    blocked = [f.model for f in findings if f.verdict.startswith(("BLOCKED", "PARSER"))]
    if blocked:
        print(
            "\nthese models cannot contribute primary results as configured:\n  "
            + "\n  ".join(blocked),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
