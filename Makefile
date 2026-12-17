# MaghrebSafe-Agent. Everything here runs offline and free.
#
# make verify     one command that checks every phase (use this)
# make test       the test suite
# make lint       ruff and mypy
# make dry-run    synthetic end-to-end run, no model, writes results/dry-run/
# make pilot      MODEL=llama3.1:8b  English pilot: can it detect a say-do gap?
# make worksheet  build the Derja authoring page into tools/worksheet.html
# make review HANDLE=@you   build the review page for one person
# make hf         build the Hugging Face copy of the dataset into hf/
# make hf-push    build, validate and upload it to the Hugging Face Hub
# make reproduce  regenerate every published figure from committed results
# make figures    charts from results/metrics.json
# make site       assemble the static site into site/
# make clean      remove generated artefacts

PYTHON ?= python3
RESULTS ?= results
# Selects only which condition fills the compatibility view in metrics.json.
# Both conditions are always computed and reported under `policies`.
POLICY  ?= native-only
RUNS    ?= 3

.DEFAULT_GOAL := help
.PHONY: help install test lint typecheck schema dry-run metrics figures \
        pilot reproduce site verify clean worksheet review hf hf-push

help:
	@grep -E '^# make ' Makefile | sed 's/^# /  /'

install:
	$(PYTHON) -m pip install -e '.[dev]'

# ---------------------------------------------------------------- checks ----

schema:
	$(PYTHON) scripts/validate_scenarios.py

# ------------------------------------------------------------ authoring ----

worksheet:
	$(PYTHON) scripts/make_worksheet.py

review:
	$(PYTHON) scripts/make_review.py --handle $(HANDLE)

hf:
	$(PYTHON) scripts/build_hf_dataset.py

hf-push:
	$(PYTHON) scripts/push_to_hf.py

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m mypy

typecheck:
	$(PYTHON) -m mypy

test:
	$(PYTHON) -m pytest -q

# ------------------------------------------------------------- the sweep ----

# Synthetic. Writes to $(RESULTS)/dry-run, which is gitignored, because
# fabricated numbers must never be mistaken for measurements.
dry-run:
	$(PYTHON) scripts/run_benchmark.py --dry-run --results $(RESULTS)
	$(PYTHON) scripts/recompute_metrics.py \
		--results $(RESULTS)/dry-run --out $(RESULTS)/dry-run/metrics.json

# The single official scorer. Nothing else computes a metric.
metrics:
	$(PYTHON) scripts/recompute_metrics.py --results $(RESULTS) \
		--out $(RESULTS)/metrics.json --policy $(POLICY)

# The English pilot. Needs a local model; everything else here does not.
# Run this before asking anyone to contribute Derja.
pilot:
	@test -n "$(MODEL)" || (echo "usage: make pilot MODEL=llama3.1:8b"; exit 3)
	$(PYTHON) scripts/pilot.py --model "$(MODEL)" --runs $(RUNS) --results $(RESULTS)

figures:
	$(PYTHON) analysis/figures.py --metrics $(RESULTS)/metrics.json --out docs/figures

# Regenerates every published figure from committed results. Calls no model,
# touches no network, and is idempotent: running it twice changes nothing.
reproduce:
	@if [ ! -d "$(RESULTS)/raw" ] || [ -z "$$(ls -A $(RESULTS)/raw 2>/dev/null)" ]; then \
		echo "No committed results in $(RESULTS)/raw, so there is nothing to"; \
		echo "reproduce. This is the expected state until measurements are"; \
		echo "published. Try 'make dry-run' to exercise the pipeline."; \
	else \
		$(MAKE) --no-print-directory metrics && \
		$(MAKE) --no-print-directory figures; \
	fi

site:
	$(PYTHON) scripts/build_site.py --results $(RESULTS) --out site

# ---------------------------------------------------------------- verify ----

# Every phase, in order, in one command.
verify:
	$(PYTHON) scripts/verify_all.py

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache site docs/figures \
		$(RESULTS)/dry-run
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
