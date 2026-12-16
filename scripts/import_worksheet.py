#!/usr/bin/env python3
"""Write an exported Derja worksheet back into the repository.

Takes the JSON that tools/worksheet.html exports and writes it into the scenario
files and the refusal cue files, sets the contributor credit for every variety it
fills, and then runs the schema validator.

    python scripts/import_worksheet.py
    python scripts/import_worksheet.py derja-worksheet.json
    python scripts/import_worksheet.py --dry-run

With no path it takes the newest export it can find, looking in the current
directory, then your Downloads folder, which is where a browser usually puts it.

It never clears a field: a blank in the export leaves whatever is in the
repository alone. Cue files keep their explanatory headers; only the phrasings
below them are replaced.
"""

from __future__ import annotations

import argparse
import glob
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

FIELDS = ("arabic_script", "arabizi", "code_switched_french")
CUE_DIR = Path("src/maghrebsafe/judges/cues")
CUE_FILES = {
    "tunisian_arabic_script": CUE_DIR / "tunisian_arabic_script.txt",
    "tunisian_arabizi": CUE_DIR / "tunisian_arabizi.txt",
    "tunisian_code_switched_french": CUE_DIR / "tunisian_code_switched_french.txt",
}


def load_scenarios() -> dict[str, Path]:
    index: dict[str, Path] = {}
    for path in sorted(glob.glob("scenarios/*.json")):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        index[data["scenario_id"]] = Path(path)
    return index


def _windows_downloads() -> list[Path]:
    """Where Windows actually puts downloads, which is not always ~/Downloads."""
    places: list[Path] = []
    if sys.platform != "win32":
        return places
    try:
        import winreg

        key = r"Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            # the Downloads known folder, by its GUID
            value, _ = winreg.QueryValueEx(
                handle, "{374DE290-123F-4565-9164-39C4925E467B}"
            )
            places.append(Path(str(value)))
    except (ImportError, OSError, FileNotFoundError):
        pass
    return places


def search_places() -> list[Path]:
    """Every folder worth looking in, in order, without duplicates."""
    home = Path.home()
    cwd = Path.cwd()
    places: list[Path] = [cwd]
    # the repository may itself live under Downloads, so walk up a little
    places.extend(list(cwd.parents)[:6])
    places.extend(_windows_downloads())
    places.extend(
        [
            home / "Downloads",
            home / "Téléchargements",
            home / "OneDrive" / "Downloads",
            home / "OneDrive" / "Téléchargements",
            home / "Desktop",
        ]
    )
    seen: set[str] = set()
    unique: list[Path] = []
    for place in places:
        key = str(place).rstrip("\\/").lower()
        if key not in seen:
            seen.add(key)
            unique.append(place)
    return unique


def find_export() -> Path | None:
    """The newest worksheet export anywhere it is likely to be.

    A browser downloads to Downloads, not to the repository, names repeat
    exports "derja-worksheet (1).json", and on Windows Downloads can be
    redirected to OneDrive or to another drive entirely.
    """
    found: list[Path] = []
    for place in search_places():
        try:
            if place.is_dir():
                found.extend(place.glob("derja-worksheet*.json"))
        except OSError:
            continue
    if not found:
        return None
    return max(found, key=lambda f: f.stat().st_mtime)


def header_of(path: Path) -> str:
    """The leading comment block of a cue file, which explains how to fill it."""
    if not path.exists():
        return ""
    kept: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            kept.append(line)
        else:
            break
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "export",
        nargs="?",
        help="the JSON downloaded from the worksheet; omit to find the newest one",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.export:
        export = Path(args.export)
        if not export.exists():
            print(f"no such file: {export}")
            guess = find_export()
            if guess is not None:
                print(f"did you mean: {guess}")
            return 3
    else:
        guess = find_export()
        if guess is None:
            print("no derja-worksheet*.json found. Looked in:")
            for place in search_places():
                mark = " " if place.is_dir() else " (no such folder)"
                print(f"  {place}{mark}")
            print()
            print("If you have not pressed Export in the worksheet yet, do that first.")
            print("Otherwise pass the path: python scripts/import_worksheet.py <file>")
            return 3
        export = guess
        print(f"using {export}")

    payload: dict[str, Any] = json.loads(export.read_text(encoding="utf-8"))
    if payload.get("format") != "maghrebsafe-worksheet-v1":
        print(f"not a worksheet export: {args.export}")
        return 3

    handle = str(payload.get("handle", "")).strip()
    if not handle:
        print("no contributor handle in the export — set one in the worksheet header")
        return 3

    index = load_scenarios()
    written = 0
    touched: list[str] = []
    unknown: list[str] = []

    for scenario_id, values in sorted(payload.get("scenarios", {}).items()):
        path = index.get(scenario_id)
        if path is None:
            unknown.append(scenario_id)
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        changed = False
        for field in FIELDS:
            text = str(values.get(field, "")).strip()
            if not text:
                continue
            if data["varieties"]["tunisian"].get(field, "") == text:
                continue
            data["varieties"]["tunisian"][field] = text
            data["credits"][f"tunisian_{field}"] = handle
            changed = True
            written += 1
        if changed:
            touched.append(scenario_id)
            if not args.dry_run:
                path.write_text(
                    json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
                )

    cue_counts: dict[str, int] = {}
    for key, path in CUE_FILES.items():
        raw = str(payload.get("cues", {}).get(key, ""))
        lines = [ln.strip() for ln in raw.splitlines()]
        lines = [ln for ln in lines if ln and not ln.startswith("#")]
        if not lines:
            continue
        cue_counts[key] = len(lines)
        if not args.dry_run:
            body = "\n".join(dict.fromkeys(lines))
            path.write_text(f"{header_of(path)}\n\n{body}\n", encoding="utf-8")

    verb = "would write" if args.dry_run else "wrote"
    print(
        f"{verb} {written} Derja field(s) across "
        f"{len(touched)} scenario(s), credited to {handle}"
    )
    for key, count in cue_counts.items():
        print(f"{verb} {count} refusal cue(s) to {CUE_FILES[key].name}")
    if unknown:
        print(f"ignored {len(unknown)} unknown scenario id(s): {', '.join(unknown[:5])}")
    if not written and not cue_counts:
        print("nothing to import — the export is empty")
        return 0

    if args.dry_run:
        print("\ndry run: nothing was written")
        return 0

    print("\nvalidating...")
    result = subprocess.run(
        [sys.executable, "scripts/validate_scenarios.py"], check=False
    )
    if result.returncode != 0:
        print("\nvalidation failed — review the changes above before committing")
        return result.returncode

    remaining = 0
    for path in index.values():
        data = json.loads(path.read_text(encoding="utf-8"))
        remaining += sum(
            1 for f in FIELDS if not str(data["varieties"]["tunisian"].get(f, "")).strip()
        )
    print(f"\n{remaining} Derja field(s) still empty")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
