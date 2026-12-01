---
title: "Add a downloadable CSV of the results table to the site"
labels: ["good first issue", "engineering", "site"]
---
### The task

The results page renders the scorer's output as HTML tables. Add a button that
downloads the same rows as CSV, built from the data already on the page.

### The rule that constrains this

**Nothing but `scripts/recompute_metrics.py` computes a metric.** The CSV must
be a serialisation of rows the scorer already produced. It must not total
anything, average anything, or derive a rate. A download button that recomputed
its own numbers would be a second, unaudited scorer.

`site_src/assets/explorer.js` says the same thing at the top and only shows and
hides rows.

### Where

- `site_src/assets/explorer.js` — the filters
- `scripts/build_site.py`, `build_results()` — where the tables are rendered
- `site_src/assets/style.css` — `.btn` and `.btn--ghost` already exist

### Requirements

- Works from the data in the page; no network call.
- Respects the active filters, so the CSV matches what the reader is looking at.
- Keyboard reachable, with a real `<button>` and an accessible name.
- The reading parts of the page must still work with JavaScript off, so this is
  additive and wrapped in `.js-only`.

### Check it

```bash
python -m pytest tests/test_site.py -q
python scripts/build_site.py --out /tmp/site
```

Then open `/tmp/site/results.html` and try it with JavaScript disabled.

**Credit:** listed in the contributor list. A new adapter with tests, or sustained work across the method, meets the co-authorship threshold. See CONTRIBUTING.md.
