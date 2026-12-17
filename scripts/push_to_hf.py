#!/usr/bin/env python3
"""Publish the dataset to the Hugging Face Hub.

Run this on your own machine, after logging in once:

    hf auth login
    python scripts/push_to_hf.py --private
    python scripts/push_to_hf.py                  # public
    python scripts/push_to_hf.py --namespace some-org

Your token stays in your Hugging Face cache. This script never reads it, prints
it, or writes it anywhere.

It rebuilds the dataset files from scenarios/ first, so what is published cannot
drift from what is in the repository, then validates before uploading.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_NAME = "MaghrebSafe-Agent"
BUILD_DIR = Path("hf")


def fail(message: str, code: int = 3) -> int:
    print(f"\n{message}", file=sys.stderr)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--private", action="store_true", help="create it private, to look at first"
    )
    parser.add_argument(
        "--namespace", default="", help="an org; defaults to the logged-in account"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="build and validate, upload nothing"
    )
    args = parser.parse_args()

    try:
        from huggingface_hub import HfApi
        from huggingface_hub.errors import HfHubHTTPError
    except ImportError:
        return fail(
            "huggingface_hub is missing. Install it with:\n"
            '    pip install -U "huggingface_hub[cli]"'
        )

    api = HfApi()
    try:
        me = api.whoami()
    except Exception:
        return fail("Not logged in. Run:\n    hf auth login")

    namespace = args.namespace or str(me.get("name", "")).strip()
    if not namespace:
        return fail(
            "Could not read your username. Pass it:\n"
            "    python scripts/push_to_hf.py --namespace <your-hf-username>"
        )
    repo_id = f"{namespace}/{REPO_NAME}"

    print(f"logged in as : {me.get('name')}")
    print(f"publishing to: {repo_id}")
    print(f"visibility   : {'private' if args.private else 'public'}")
    print()

    print("rebuilding the dataset files from scenarios/")
    build = subprocess.run(
        [sys.executable, "scripts/build_hf_dataset.py", "--out", str(BUILD_DIR)],
        check=False,
    )
    if build.returncode != 0:
        return fail("the build step failed; nothing was uploaded", build.returncode)

    print("\nvalidating")
    check = subprocess.run(
        [sys.executable, "scripts/validate_scenarios.py"],
        check=False,
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        print(check.stdout)
        return fail("validation failed; nothing was uploaded", check.returncode)

    rows = [
        json.loads(line)
        for line in (BUILD_DIR / "prompts.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    empty = [r["scenario_id"] for r in rows if not str(r["prompt"]).strip()]
    if empty:
        return fail(f"empty prompts, nothing uploaded: {empty}")
    varieties = sorted({r["variety"] for r in rows})
    print(f"  {len(rows)} rows across {len(varieties)} varieties, every prompt non-empty")

    if args.dry_run:
        print(f"\ndry run: built and validated {BUILD_DIR}/, uploaded nothing")
        return 0

    print(f"\ncreating {repo_id} if it does not exist")
    try:
        api.create_repo(
            repo_id=repo_id,
            repo_type="dataset",
            private=args.private,
            exist_ok=True,
        )
    except HfHubHTTPError as exc:
        return fail(f"could not create the dataset repo:\n{exc}")

    print("uploading")
    try:
        api.upload_folder(
            repo_id=repo_id,
            repo_type="dataset",
            folder_path=str(BUILD_DIR),
            commit_message=(
                f"Publish {REPO_NAME}: {len(rows) // len(varieties)} scenarios "
                f"in {len(varieties)} language varieties"
            ),
        )
    except HfHubHTTPError as exc:
        return fail(f"upload failed:\n{exc}")

    url = f"https://huggingface.co/datasets/{repo_id}"
    print(f"\ndone: {url}")
    if args.private:
        print("It is private. Make it public from the Settings tab when you are happy.")
    print("Put that link in the Baobab form as the dataset link.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
