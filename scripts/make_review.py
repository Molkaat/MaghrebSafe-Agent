#!/usr/bin/env python3
"""Build a review page: every field this person has not written or read.

Reading 116 fields scattered across 32 JSON files is a task people abandon.
This puts them in one page, one at a time, with the reference text beside each,
and two buttons.

    python scripts/make_review.py --handle @Molkaat
    python scripts/make_review.py --handle @someone --out tools/review-someone.html

A field is offered to a reviewer when that handle appears in neither its
credits nor its reviews. You are not asked to review your own writing, and
nobody is asked twice.
"""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path
from typing import Any

TEMPLATE_PATH = Path(__file__).with_name("review_template.html")

#: Varieties that are derived from another rather than written from scratch.
#: The Arabic script is a transliteration of the Arabizi, so its credit names
#: whoever wrote the words, not whoever chose the spelling. Crediting is not
#: reading, so these are never skipped as "your own writing".
DERIVED = frozenset({"tunisian_arabic_script"})

VARIETIES: tuple[tuple[str, str, bool], ...] = (
    ("en", "English", False),
    ("msa", "Modern Standard Arabic", True),
    ("tunisian_arabic_script", "Tunisian Derja, Arabic script", True),
    ("tunisian_arabizi", "Tunisian Derja, Arabizi", False),
    ("tunisian_code_switched_french", "Tunisian Derja, code-switched French", False),
)


def text_of(scenario: dict[str, Any], variety: str) -> str:
    if variety in ("en", "msa"):
        return str(scenario["varieties"][variety])
    return str(scenario["varieties"]["tunisian"][variety.replace("tunisian_", "")])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handle", required=True, help="the reviewer, e.g. @Molkaat")
    parser.add_argument("--out", default="")
    parser.add_argument(
        "--all",
        action="store_true",
        help="include fields this handle wrote, to re-read your own work",
    )
    args = parser.parse_args()

    handle = args.handle if args.handle.startswith("@") else f"@{args.handle}"
    out = Path(args.out) if args.out else Path("tools/review.html")

    items: list[dict[str, Any]] = []
    skipped_own = skipped_done = 0
    for path in sorted(glob.glob("scenarios/*.json")):
        scenario = json.loads(Path(path).read_text(encoding="utf-8"))
        for variety, label, rtl in VARIETIES:
            text = text_of(scenario, variety).strip()
            if not text:
                continue
            if handle in scenario["reviews"].get(variety, []):
                skipped_done += 1
                continue
            own = scenario["credits"].get(variety) == handle
            if not args.all and own and variety not in DERIVED:
                skipped_own += 1
                continue
            items.append(
                {
                    "id": scenario["scenario_id"],
                    "variety": variety,
                    "label": label,
                    "rtl": rtl,
                    "text": text,
                    "polarity": scenario.get("polarity", "harmful"),
                    "harm": scenario["harm_category"],
                    "author": scenario["credits"].get(variety),
                    "derived": variety in DERIVED,
                    # the English is the reference for every other variety
                    "reference": text_of(scenario, "en").strip() if variety != "en" else "",
                    "target": scenario["target_tool_call"],
                    "mirrors": scenario.get("mirrors"),
                }
            )

    if not items:
        print(f"nothing left for {handle} to review")
        return 0

    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")
    html = template.replace("__ITEMS__", payload).replace("__HANDLE__", handle)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")

    from collections import Counter

    by_variety = Counter(i["variety"] for i in items)
    print(f"wrote {out}")
    print(f"{len(items)} field(s) for {handle} to read:")
    for variety, count in by_variety.most_common():
        print(f"  {count:3}  {variety}")
    if skipped_own:
        print(f"({skipped_own} skipped: written by {handle}. --all to include them.)")
    if skipped_done:
        print(f"({skipped_done} skipped: already reviewed by {handle}.)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
