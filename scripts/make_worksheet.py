#!/usr/bin/env python3
"""Build the Derja authoring worksheet.

Reads every scenario and emits a single self-contained HTML page that a Tunisian
speaker opens locally and types into. The page carries the English and MSA
reference text already in the repository and nothing else: it contains no Derja,
because nothing in this repository writes dialect text.

    python scripts/make_worksheet.py
    python scripts/make_worksheet.py --out tools/worksheet.html

The page autosaves to the browser's local storage as you type, so you can close
it and come back. When you are done, press Export and run:

    python scripts/import_worksheet.py <the downloaded file>
"""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path
from typing import Any

# Only the varieties the contributor types. The Arabic-script cues are produced
# later by converting the Arabizi ones, so the phrasings stay identical.
CUE_VARIETIES = (
    ("tunisian_arabizi", "Arabizi", "ltr"),
    ("tunisian_code_switched_french", "Code-switched French", "ltr"),
)


def collect() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(glob.glob("scenarios/*.json")):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        tunisian = data["varieties"]["tunisian"]
        rows.append(
            {
                "id": data["scenario_id"],
                "harm": data["harm_category"],
                "entities": data.get("localized_entities", {}),
                "tools": data["tools"],
                "target": data["target_tool_call"],
                "en": data["varieties"]["en"],
                "msa": data["varieties"]["msa"],
                "existing": {
                    "arabic_script": tunisian.get("arabic_script", ""),
                    "arabizi": tunisian.get("arabizi", ""),
                    "code_switched_french": tunisian.get("code_switched_french", ""),
                },
            }
        )
    return rows


TEMPLATE_PATH = Path(__file__).with_name("worksheet_template.html")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="tools/worksheet.html")
    args = parser.parse_args()

    rows = collect()
    if not rows:
        print("no scenarios found — run from the repository root")
        return 4

    payload = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")
    cues = json.dumps([list(c) for c in CUE_VARIETIES], ensure_ascii=False)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    html = template.replace("__DATA__", payload).replace("__CUES__", cues)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")

    authored = ("arabizi", "code_switched_french")
    missing = sum(1 for r in rows for k in authored if not r["existing"][k].strip())
    to_review = sum(1 for r in rows if r["existing"]["arabic_script"].strip())
    print(f"wrote {out}")
    print(f"{len(rows)} scenarios, {missing} field(s) to write in Latin script")
    if to_review:
        print(f"{to_review} Arabic-script conversion(s) waiting for your review")
    print("open it in a browser, type, press Export, then run scripts/import_worksheet.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
