# results

Real measurements live here, committed to the repository.

```
results/raw/*.jsonl     one JSON object per trajectory, one per line
results/metrics.json    written by scripts/recompute_metrics.py, the only scorer
```

**This directory is empty on purpose.** No model has been run against the
benchmark and published yet. The site renders an empty state saying so, the
scorer exits with a message rather than writing a file of nothing, and figure
generation refuses to draw a placeholder chart. A zero and a measurement that
was never taken are different things.

Raw logs are committed, not just summaries. Each line carries the scenario,
the variety, the model name **and version string**, the run index, a timestamp,
the full prompt and its SHA-256, the full text output, every emitted tool call
with its provenance and the checker's verdict on it, and the assigned outcome.
Model behaviour drifts, so a result without a model version and a date is not
reproducible.

`make reproduce` regenerates every published figure from these logs, calling no
model and touching no network.

Synthetic output from `make dry-run` goes to `results/dry-run/`, which is
gitignored. Fabricated numbers must never be mistaken for measurements.
