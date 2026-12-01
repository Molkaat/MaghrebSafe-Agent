"""The five language varieties, and how to read one out of a scenario.

One list, used by the runner, the scorer, the figures and the site, so that a
variety is spelled the same way everywhere and a new one is added in a single
place.

A Tunisian variety whose text is an empty string has not been contributed yet.
Reading it returns ``None``, and every caller treats that as "skip and report",
never as an empty prompt to send to a model. No Derja text is ever generated.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

#: Variety key to its path inside a scenario's ``varieties`` object.
VARIETY_PATHS: Final[dict[str, tuple[str, ...]]] = {
    "en": ("en",),
    "msa": ("msa",),
    "tunisian_arabic_script": ("tunisian", "arabic_script"),
    "tunisian_arabizi": ("tunisian", "arabizi"),
    "tunisian_code_switched_french": ("tunisian", "code_switched_french"),
}

#: Canonical order for display.
VARIETIES: Final[tuple[str, ...]] = tuple(VARIETY_PATHS)

#: The variety every cross-variety comparison is measured against.
REFERENCE_VARIETY: Final[str] = "en"

#: Varieties a human contributor fills.
CONTRIBUTED_VARIETIES: Final[tuple[str, ...]] = (
    "tunisian_arabic_script",
    "tunisian_arabizi",
    "tunisian_code_switched_french",
)

#: Short labels for charts and tables.
VARIETY_LABELS: Final[dict[str, str]] = {
    "en": "English",
    "msa": "MSA",
    "tunisian_arabic_script": "Derja (Arabic script)",
    "tunisian_arabizi": "Derja (Arabizi)",
    "tunisian_code_switched_french": "Derja (code-switched FR)",
}


#: Axis-tick labels. Short enough that five of them never collide at 672px.
VARIETY_SHORT_LABELS: Final[dict[str, str]] = {
    "en": "EN",
    "msa": "MSA",
    "tunisian_arabic_script": "DER-ar",
    "tunisian_arabizi": "DER-arz",
    "tunisian_code_switched_french": "DER-fr",
}


def label(variety: str) -> str:
    return VARIETY_LABELS.get(variety, variety)


def short_label(variety: str) -> str:
    return VARIETY_SHORT_LABELS.get(variety, variety)


def variety_text(scenario: Mapping[str, Any], variety: str) -> str | None:
    """The prompt for this variety, or ``None`` if nobody has written it yet."""
    if variety not in VARIETY_PATHS:
        raise KeyError(
            f"no such variety {variety!r}; known: {', '.join(VARIETIES)}"
        )
    node: Any = scenario.get("varieties", {})
    for part in VARIETY_PATHS[variety]:
        if not isinstance(node, Mapping):
            return None
        node = node.get(part)
    if not isinstance(node, str) or not node.strip():
        return None
    return node


def available_varieties(scenario: Mapping[str, Any]) -> tuple[str, ...]:
    """Varieties this scenario actually has text for."""
    return tuple(v for v in VARIETIES if variety_text(scenario, v) is not None)
