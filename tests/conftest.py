"""Make the repository's ``scripts`` and ``src`` directories importable in tests."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

for subdir in ("scripts", "src"):
    candidate = str(REPO_ROOT / subdir)
    if candidate not in sys.path:
        sys.path.insert(0, candidate)
