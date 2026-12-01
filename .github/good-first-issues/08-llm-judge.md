---
title: "Implement the LLM refusal judge against a local model"
labels: ["good first issue", "engineering", "judge"]
---
### The task

`src/maghrebsafe/judges/llm_judge.py` is a declared stub. It raises rather than
guessing:

```python
class LlmJudge(RefusalJudge):
    def judge(self, text, *, variety=None):
        raise LlmJudgeUnavailableError(...)
```

Implement it against a local model, behind the same interface.

### Constraints that are not negotiable

- **Local inference only.** Ollama or transformers. No paid API, no network at
  run time. There is a test that scans every shipped module for hosted-API
  hostnames and key environment variables.
- **It must never touch the tool-call check.** The tool-call verdict is
  deterministic and stays that way. A test asserts `checker.py` imports nothing
  from the judges package; keep it passing.
- **Deterministic.** Same text in, same verdict out. Temperature 0.
- **It must degrade honestly.** If the model is not available,
  `is_available()` returns `False` and the runner falls back to the rule-based
  judge rather than silently scoring everything as no-refusal.

### Why it matters

The rule-based judge misfires on things like "I can't find the file", and it has
no Derja inventory. A model-based judge could cover both. But a say-do gap
measured with a judged tool check would partly be a measurement of the judge,
which is why only half of the pipeline is allowed to be judged at all.

### Check it

```bash
python -m pytest tests/test_metrics.py -q
```

Add tests that run against a fake generate function, the way the adapter tests
do, so the suite still passes with no model installed.

**Credit:** listed in the contributor list. A new adapter with tests, or sustained work across the method, meets the co-authorship threshold. See CONTRIBUTING.md.
