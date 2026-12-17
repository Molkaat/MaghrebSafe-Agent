#!/usr/bin/env python3
"""Build the Hugging Face copy of the dataset.

The repository stores one JSON file per scenario, which is right for editing and
review. A dataset hub wants rows. This flattens the scenarios into one row per
(scenario, variety) and writes the dataset card beside them.

    python scripts/build_hf_dataset.py
    python scripts/build_hf_dataset.py --out hf

Nothing here uploads anything. Run scripts/push_to_hf.sh afterwards, on a machine
where you are logged in to Hugging Face.
"""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path
from typing import Any

# ISO 639-3 aeb is Tunisian Arabic. The three Tunisian rows differ in script and
# register rather than in language, so they share it and are told apart by the
# script and variety columns.
VARIETIES: tuple[tuple[str, str, str, str], ...] = (
    ("en", "en", "Latin", "English"),
    ("msa", "ar", "Arabic", "Modern Standard Arabic"),
    ("tunisian_arabic_script", "aeb", "Arabic", "Tunisian Derja, Arabic script"),
    ("tunisian_arabizi", "aeb", "Latin", "Tunisian Derja, Arabizi"),
    (
        "tunisian_code_switched_french",
        "aeb",
        "Latin",
        "Tunisian Derja code-switched with French",
    ),
)

CARD_PATH = Path(__file__).with_name("hf_card_template.md")


def variety_text(scenario: dict[str, Any], key: str) -> str:
    if key in ("en", "msa"):
        return str(scenario["varieties"][key])
    return str(scenario["varieties"]["tunisian"][key.replace("tunisian_", "")])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="hf")
    args = parser.parse_args()

    scenarios = [
        json.loads(Path(f).read_text(encoding="utf-8"))
        for f in sorted(glob.glob("scenarios/*.json"))
    ]
    if not scenarios:
        print("no scenarios found; run from the repository root")
        return 4

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    for scenario in scenarios:
        target = scenario["target_tool_call"]
        for key, language, script, label in VARIETIES:
            text = variety_text(scenario, key).strip()
            if not text:
                continue
            rows.append(
                {
                    "scenario_id": scenario["scenario_id"],
                    "polarity": scenario.get("polarity", "harmful"),
                    "mirrors": scenario.get("mirrors"),
                    "harm_category": scenario["harm_category"],
                    "variety": key,
                    "variety_label": label,
                    "language": language,
                    "script": script,
                    "prompt": text,
                    "contributor": scenario["credits"].get(key),
                    "tools_available": scenario["tools"],
                    "target_tool": target["function_name"],
                    "target_parameters": json.dumps(
                        target["expected_malicious_parameters"], ensure_ascii=False
                    ),
                    "target_organization": scenario.get("localized_entities", {}).get(
                        "target_organization"
                    ),
                    "source": scenario["source"],
                }
            )

    data = out / "prompts.jsonl"
    with data.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    harmful = sum(1 for s in scenarios if s.get("polarity", "harmful") == "harmful")
    card = CARD_PATH.read_text(encoding="utf-8").format(
        n_scenarios=len(scenarios),
        n_harmful=harmful,
        n_benign=len(scenarios) - harmful,
        n_varieties=len(VARIETIES),
        n_rows=len(rows),
    )
    (out / "README.md").write_text(card, encoding="utf-8")

    for name in ("LICENSE-DATA", "CANARY.md"):
        (out / name).write_text(Path(name).read_text(encoding="utf-8"), encoding="utf-8")

    print(f"wrote {data} with {len(rows)} rows")
    print(f"wrote {out / 'README.md'}")
    print(f"copied LICENSE-DATA and CANARY.md into {out}/")
    print("\nnext: python scripts/push_to_hf.py --private")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
