#!/usr/bin/env python3
"""Point the repository at its real GitHub slug.

Four files name the repository: the README's links, the citation metadata, the
issue-template contact links, and the site builder's default. Until they agree
with where the code actually lives, every link and the Pages URL are wrong.

    python scripts/set_repo.py your-handle/maghrebsafe-agent
    python scripts/set_repo.py your-handle/maghrebsafe-agent --check

Idempotent: running it twice changes nothing the second time. --check reports
what would change and exits 1 if anything would, which is what CI would use.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

#: Files that name the repository, and what the Pages subdomain is built from.
TARGETS = (
    "README.md",
    "CITATION.cff",
    ".github/ISSUE_TEMPLATE/config.yml",
    "scripts/build_site.py",
    "CONTRIBUTING.md",
)

SLUG = re.compile(r"^(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)/"
                  r"(?P<name>[A-Za-z0-9._-]{1,100})$")

OLD_SLUG = "maghrebsafe/maghrebsafe-agent"
OLD_PAGES = "maghrebsafe.github.io/maghrebsafe-agent"


def pages_url(owner: str, name: str) -> str:
    return f"{owner.lower()}.github.io/{name}"


def rewrite(text: str, owner: str, name: str) -> str:
    """Replace every occurrence of the old slug and Pages host."""
    out = text.replace(OLD_PAGES, pages_url(owner, name))
    return out.replace(OLD_SLUG, f"{owner}/{name}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("slug", help="owner/name, e.g. molka-trabelsi/maghrebsafe-agent")
    parser.add_argument("--check", action="store_true",
                        help="report what would change and exit 1 if anything would")
    args = parser.parse_args(argv)

    matched = SLUG.match(args.slug)
    if not matched:
        print(f"not a GitHub slug: {args.slug!r}. Expected owner/name.", file=sys.stderr)
        return 3
    owner, name = matched.group("owner"), matched.group("name")

    changed: list[tuple[str, int]] = []
    for relative in TARGETS:
        path = REPO_ROOT / relative
        if not path.is_file():
            print(f"missing: {relative}", file=sys.stderr)
            return 1
        before = path.read_text(encoding="utf-8")
        after = rewrite(before, owner, name)
        if after == before:
            continue
        hits = before.count(OLD_SLUG) + before.count(OLD_PAGES)
        changed.append((relative, hits))
        if not args.check:
            path.write_text(after, encoding="utf-8")

    if not changed:
        print(f"already pointing at {owner}/{name}; nothing to change.")
        return 0

    verb = "would update" if args.check else "updated"
    for relative, hits in changed:
        print(f"  {verb} {relative} ({hits} reference(s))")
    print(f"\n{verb}: {len(changed)} file(s) -> {owner}/{name}")
    print(f"site will publish at https://{pages_url(owner, name)}/")
    return 1 if args.check else 0


if __name__ == "__main__":
    raise SystemExit(main())
