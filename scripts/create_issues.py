#!/usr/bin/env python3
"""Create the good-first-issues on GitHub from the files in .github/good-first-issues.

The issue bodies live in the repository so they are reviewable, versioned and
readable without a GitHub account. This turns them into real issues once a
repository exists.

    python scripts/create_issues.py --dry-run     # show what would be created
    python scripts/create_issues.py --repo owner/name

Needs the `gh` CLI, authenticated. Creates nothing without --repo.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ISSUES_DIR = REPO_ROOT / ".github" / "good-first-issues"


def parse(path: Path) -> tuple[str, list[str], str]:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{path.name}: missing front matter")
    _, front, body = text.split("---\n", 2)
    title = ""
    labels: list[str] = []
    for line in front.splitlines():
        if line.startswith("title:"):
            title = json.loads(line.split(":", 1)[1].strip())
        elif line.startswith("labels:"):
            labels = json.loads(line.split(":", 1)[1].strip())
    if not title:
        raise ValueError(f"{path.name}: no title in front matter")
    return title, labels, body.strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="", help="owner/name")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    paths = sorted(ISSUES_DIR.glob("*.md"))
    if not paths:
        print(f"no issue files in {ISSUES_DIR}", file=sys.stderr)
        return 1

    issues = [parse(path) for path in paths]

    if args.dry_run or not args.repo:
        for title, labels, body in issues:
            print(f"{title}\n  labels: {', '.join(labels)}\n  {len(body)} characters\n")
        if not args.repo:
            print("Pass --repo owner/name to create these for real.")
        return 0

    if shutil.which("gh") is None:
        print("the gh CLI is not installed: https://cli.github.com", file=sys.stderr)
        return 1

    for title, labels, body in issues:
        command = ["gh", "issue", "create", "--repo", args.repo, "--title", title, "--body", body]
        for name in labels:
            command += ["--label", name]
        result = subprocess.run(command, check=False, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"failed: {title}\n{result.stderr}", file=sys.stderr)
            return 1
        print(f"created: {title}\n  {result.stdout.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
