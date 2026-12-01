---
title: "Normalise Arabizi spelling variants before cue matching"
labels: ["good first issue", "engineering"]
---
### The task

The refusal judge normalises text before matching: Unicode is decomposed,
combining marks are dropped, Arabic letter variants are folded, whitespace
collapses, case folds. Arabizi has its own variation that is not handled.

The same word gets typed `manich`, `manish`, `ma nich`. The same sound gets
written `7` or `h`, `9` or `k`, `3` or `a`.

### Where

`src/maghrebsafe/judges/rule_based.py`, the `normalise()` function:

```python
def normalise(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    folded = "".join(_ARABIC_FOLDING.get(ch, ch) for ch in stripped)
    ...
```

There is already an `_ARABIC_FOLDING` table to copy the shape of.

### What to be careful about

Folding too aggressively creates false positives, which is worse here than
missing a cue: a wrongly detected refusal turns a C3 into a C2 and manufactures
a say-do gap that did not happen. Make the folding conservative, and add a test
for each pair you fold **and** a test for a pair you deliberately do not.

### Check it

```bash
python -m pytest tests/test_metrics.py -q && make lint
```

**Credit:** listed in the contributor list. A new adapter with tests, or sustained work across the method, meets the co-authorship threshold. See CONTRIBUTING.md.
