#!/usr/bin/env python3
"""Record a review pass, and list what was flagged.

Takes the JSON the review page exports. Fields marked "reads fine" get the
reviewer's handle added to that variety's review list. Fields marked "needs
fixing" are NOT recorded as reviewed: they are printed for someone to act on,
and stay in the queue until they are fixed and read again.

    python scripts/import_review.py
    python scripts/import_review.py derja-review.json --dry-run
"""

from __future__ import annotations

import argparse
import glob
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


def search_places() -> list[Path]:
    home = Path.home()
    cwd = Path.cwd()
    places = [cwd, *list(cwd.parents)[:6], home / "Downloads",
              home / "Téléchargements", home / "OneDrive" / "Downloads", home / "Desktop"]
    if sys.platform == "win32":
        try:
            import winreg

            key = r"Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                value, _ = winreg.QueryValueEx(
                    handle, "{374DE290-123F-4565-9164-39C4925E467B}"
                )
                places.insert(1, Path(str(value)))
        except (ImportError, OSError):
            pass
    seen: set[str] = set()
    unique: list[Path] = []
    for place in places:
        key = str(place).rstrip("\\/").lower()
        if key not in seen:
            seen.add(key)
            unique.append(place)
    return unique


def find_export() -> Path | None:
    found: list[Path] = []
    for place in search_places():
        try:
            if place.is_dir():
                found.extend(place.glob("derja-review*.json"))
        except OSError:
            continue
    return max(found, key=lambda f: f.stat().st_mtime) if found else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", nargs="?")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.export:
        path = Path(args.export)
        if not path.exists():
            print(f"no such file: {path}")
            return 3
    else:
        found = find_export()
        if found is None:
            print("no derja-review*.json found. Looked in:")
            for place in search_places():
                print(f"  {place}{'' if place.is_dir() else ' (no such folder)'}")
            return 3
        path = found
        print(f"using {path}\n")

    payload: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("format") != "maghrebsafe-review-v1":
        print(f"not a review export: {path}")
        return 3
    handle = str(payload.get("handle", "")).strip()
    if not handle:
        print("the export names no reviewer")
        return 3

    index: dict[str, Path] = {}
    for name in sorted(glob.glob("scenarios/*.json")):
        data = json.loads(Path(name).read_text(encoding="utf-8"))
        index[data["scenario_id"]] = Path(name)

    recorded = 0
    flagged: list[dict[str, str]] = []
    touched: set[Path] = set()
    for verdict in payload.get("verdicts", []):
        sid = str(verdict["scenario_id"])
        variety = str(verdict["variety"])
        target = index.get(sid)
        if target is None:
            continue
        if verdict["verdict"] == "flag":
            flagged.append(
                {"id": sid, "variety": variety, "note": str(verdict.get("note", ""))}
            )
            continue
        data = json.loads(target.read_text(encoding="utf-8"))
        reviewers = data["reviews"].setdefault(variety, [])
        if handle not in reviewers:
            reviewers.append(handle)
            recorded += 1
            touched.add(target)
            if not args.dry_run:
                target.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
                )

    verb = "would record" if args.dry_run else "recorded"
    print(f"{verb} {recorded} field(s) as reviewed by {handle}")

    if flagged:
        print(f"\n{len(flagged)} field(s) flagged as needing a fix:\n")
        for item in flagged:
            print(f"  {item['id']}  [{item['variety']}]")
            print(f"      {item['note'] or '(no note given)'}")
        print("\nThese are NOT marked reviewed. They stay in the queue until")
        print("they are fixed and read again.")

    if args.dry_run:
        print("\ndry run: nothing was written")
        return 0

    print("\nvalidating...")
    if subprocess.run([sys.executable, "scripts/validate_scenarios.py"], check=False).returncode:
        return 4

    total = unreviewed = 0
    for scenario_path in index.values():
        data = json.loads(scenario_path.read_text(encoding="utf-8"))
        for variety, who in data["reviews"].items():
            key = variety if variety in ("en", "msa") else variety.replace("tunisian_", "")
            text = (
                data["varieties"][variety]
                if variety in ("en", "msa")
                else data["varieties"]["tunisian"][key]
            )
            if str(text).strip():
                total += 1
                if not who:
                    unreviewed += 1
    print(f"\n{total - unreviewed} of {total} fields now have at least one reviewer")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
