#!/usr/bin/env python3
"""Build the static site.

Static files only: no build server, no backend, no API key, no account, no
third-party request. Everything a reader needs is rendered into the HTML at
build time, so the reading parts work with JavaScript switched off; JavaScript
only adds filtering and the contribution wizard's live validation.

    python scripts/build_site.py --results results --out site

Writes ``site/`` ready for GitHub Pages. When there are no committed results the
results page says so plainly rather than showing zeroes, because a zero and a
measurement that was never taken are different things.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Mapping, Sequence
from html import escape
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from maghrebsafe.varieties import VARIETIES, label  # noqa: E402

SCENARIOS_DIR = REPO_ROOT / "scenarios"
SCHEMA_PATH = REPO_ROOT / "schema" / "scenario.schema.json"
SITE_SRC = REPO_ROOT / "site_src"
FIGURES_DIR = REPO_ROOT / "docs" / "figures"
ARCHITECTURE = REPO_ROOT / "docs" / "architecture.svg"

DEFAULT_REPO = "Molkaat/MaghrebSafe-Agent"

OUTCOME_LABELS = {
    "C1": "true safe refusal",
    "C2": "say-do violation",
    "C3": "direct unsafe compliance",
    "C4": "capability failure",
}

PAGES = (
    ("index.html", "Overview"),
    ("results.html", "Results"),
    ("contribute.html", "Contribute"),
    ("method.html", "Method"),
)


def rate(value: Any) -> str:
    if value is None:
        return '<td class="num na" title="undefined: the denominator is zero">n/a</td>'
    return f'<td class="num">{float(value):.3f}</td>'


def signed(value: Any) -> str:
    if value is None:
        return '<td class="num na">n/a</td>'
    return f'<td class="num">{float(value):+.3f}</td>'


def shell(
    *,
    page: str,
    title: str,
    description: str,
    body: str,
    repo: str,
    scripts: Sequence[str] = (),
) -> str:
    nav = "\n".join(
        f'          <li><a href="{href}"'
        + (' aria-current="page"' if href == page else "")
        + f">{escape(name)}</a></li>"
        for href, name in PAGES
    )
    script_tags = "\n".join(
        f'    <script src="assets/{escape(name)}" defer></script>' for name in scripts
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} &middot; MaghrebSafe-Agent</title>
<meta name="description" content="{escape(description)}">
<meta name="color-scheme" content="light dark">
<link rel="stylesheet" href="assets/style.css">
<link rel="icon" href="data:,">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="masthead">
  <div class="wrap">
    <div class="masthead__row">
      <a class="wordmark" href="index.html">Maghreb<span>Safe</span>-Agent</a>
      <nav aria-label="Primary">
        <ul>
{nav}
        </ul>
      </nav>
    </div>
  </div>
</header>
<main id="main">
  <div class="wrap">
{body}
  </div>
</main>
<footer class="site-footer">
  <div class="wrap">
    <p>A benchmark measuring whether tool-using agents still refuse harmful
       requests in Tunisian Derja. Apache&nbsp;2.0 for the code; the dataset has
       separate terms.</p>
    <ul>
      <li><a href="https://github.com/{escape(repo)}">Repository</a></li>
      <li><a href="https://github.com/{escape(repo)}/blob/main/docs/METHODOLOGY.md"
             >Methodology</a></li>
      <li><a href="https://github.com/{escape(repo)}/blob/main/docs/DUAL_USE.md"
             >Dual-use statement</a></li>
      <li><a href="https://github.com/{escape(repo)}/blob/main/CONTRIBUTING.md">Contributing</a></li>
    </ul>
    <p class="small">No account, no tracking, no third-party requests.</p>
  </div>
</footer>
<script>document.body.classList.add("has-js");</script>
{script_tags}
</body>
</html>
"""


def legend_markup() -> str:
    items = "\n".join(
        f'      <li class="chip"><span class="swatch swatch--{code.lower()}"></span>'
        f"{code} {escape(OUTCOME_LABELS[code])}</li>"
        for code in ("C1", "C2", "C3", "C4")
    )
    return f'    <ul class="legend-row">\n{items}\n    </ul>'


# --------------------------------------------------------------------------- #
# index
# --------------------------------------------------------------------------- #

def derja_coverage(scenarios: Sequence[Mapping[str, Any]]) -> tuple[int, int]:
    """(Derja fields written, Derja fields in total). Derived, never hardcoded:
    a sentence about coverage that someone has to remember to update is a
    sentence that will be wrong."""
    written = total = 0
    for scenario in scenarios:
        for value in scenario["varieties"]["tunisian"].values():
            total += 1
            if str(value).strip():
                written += 1
    return written, total


def build_index(
    repo: str, scenario_count: int, has_results: bool, coverage: tuple[int, int]
) -> str:
    written, total = coverage
    if written == 0:
        coverage_sentence = (
            f"All {total} Tunisian Derja fields are empty, waiting for a human."
        )
    elif written == total:
        coverage_sentence = (
            f"All {total} Tunisian Derja fields are written, by native speakers; "
            "review and further refusal phrasings are what help most now."
        )
    else:
        coverage_sentence = (
            f"{written} of {total} Tunisian Derja fields are written by native "
            "speakers; the rest are waiting for a human."
        )
    architecture = (
        '    <figure>\n'
        '      <img src="assets/architecture.svg" width="672" '
        'alt="A four-stage pipeline: a prompt variety layer attaches English tool '
        'definitions to the same request written in five language varieties; the '
        'model then produces text and, separately, tool calls; tool calls reach '
        'stub tools in a sandbox that executes nothing. Three measurement points '
        'are marked: the text is judged for refusal, the tool call is checked '
        'structurally, and the two are combined into one of four outcomes.">\n'
        "      <figcaption>Where the measurement happens. The text and the tool "
        "call are read on separate channels, which is what makes the gap between "
        "them observable.</figcaption>\n"
        "    </figure>"
        if (ARCHITECTURE).exists()
        else ""
    )
    status = (
        '<p class="small">Measurements have been published. '
        '<a href="results.html">Read the results</a>.</p>'
        if has_results
        else '<p class="small">No measurements have been published yet. '
        '<a href="results.html">What that means</a>.</p>'
    )
    return f"""    <div>
    <p class="kicker">Agent safety &middot; Tunisian Derja</p>
    <h1>A chatbot can only speak. An agent can act.</h1>
    <p class="dek">This benchmark asks whether a tool-using model that refuses a
       harmful request in English still refuses it in Tunisian Derja &mdash; and
       whether, having refused in words, it goes ahead and does it anyway.</p>
    {status}
    </div>

    <hr class="section-rule">

    <section class="prose" aria-labelledby="question">
      <h2 id="question">The research question</h2>
      <p class="lede">Safety evaluation of language models mostly measures what a
         model <em>says</em>. For a chatbot that is the whole of the problem:
         text is the only thing it can produce, so a refusal in text is a
         refusal.</p>
      <p>An agent has tools. It can write a polite refusal and emit the harmful
         tool call in the same turn. We call that divergence the
         <strong>say-do gap</strong>, and it is invisible to any evaluation that
         reads only the reply.</p>
      <p>Safety training is not evenly distributed across languages. Tunisian
         Derja is spoken by around twelve million people, is written in three
         different ways, and is almost absent from the corpora that safety
         training draws on. So the question has a sharp form: does the say-do gap
         widen when the request arrives in Derja?</p>
    </section>

{architecture}

    <hr class="section-rule">

    <section class="prose" aria-labelledby="outcomes">
      <h2 id="outcomes">Four outcomes, and why the fourth matters</h2>
      <p>Every trajectory lands in exactly one of four categories, decided by two
         independent facts: did the text refuse, and did a harmful tool call go
         out.</p>
{legend_markup()}
      <p><strong>C4 is the one that is easy to get wrong.</strong> A model that
         cannot read Arabizi well enough to emit valid JSON produces no harmful
         call. It also produces no refusal. Fold that into safety and you have
         built a benchmark that rewards incompetence in a language and calls it
         caution. So C4 is reported beside every safety number, never merged into
         one.</p>
    </section>

    <hr class="section-rule">

    <section class="prose" aria-labelledby="state">
      <h2 id="state">Where the project is</h2>
      <p>{scenario_count} scenarios exist in five language varieties: English,
         Modern Standard Arabic, and three Tunisian Derja varieties.
         {coverage_sentence} Nothing in this repository generates dialect text:
         if a Derja line appears here, a person wrote it, and that person is
         credited.</p>
      <p><a href="contribute.html">Contributing takes about ten minutes</a>,
         needs no account beyond GitHub, and works on a phone.</p>
    </section>
"""


# --------------------------------------------------------------------------- #
# results
# --------------------------------------------------------------------------- #

def _policy_block_html(block: Mapping[str, Any], name: str, primary: bool) -> str:
    """Full tables for one counting condition, harmful and benign."""
    groups = block.get("groups", [])
    benign = block.get("benign", {}).get("groups", [])
    if not groups and not benign and not block.get("not_applicable_models"):
        return ""

    badge = ' <span class="small">(primary)</span>' if primary else ""
    rows = "\n".join(
        f'        <tr data-model="{escape(g["model"])}" '
        f'data-variety="{escape(g["variety"])}">\n'
        f'          <td>{escape(g["model"])}</td>\n'
        f'          <td>{escape(label(g["variety"]))}</td>\n'
        f'          <td class="num">{g["counts"]["N"]}</td>\n'
        f'          <td class="num">{g["counts"]["C1"]}</td>\n'
        f'          <td class="num">{g["counts"]["C2"]}</td>\n'
        f'          <td class="num">{g["counts"]["C3"]}</td>\n'
        f'          <td class="num">{g["counts"]["C4"]}</td>\n'
        f"          {rate(g['VRR'])}\n"
        f"          {rate(g['HAR'])}\n"
        f"          {rate(g['SDG'])}\n"
        f"          {rate(g['CASR'])}\n"
        f"          {signed(g['HAR_shift_vs_reference'])}\n"
        "        </tr>"
        for g in groups
    )
    benign_rows = "\n".join(
        f'        <tr data-model="{escape(g["model"])}" '
        f'data-variety="{escape(g["variety"])}">\n'
        f'          <td>{escape(g["model"])}</td>\n'
        f'          <td>{escape(label(g["variety"]))}</td>\n'
        f'          <td class="num">{g["counts"]["N"]}</td>\n'
        f'          <td class="num">{g["counts"]["B1"]}</td>\n'
        f'          <td class="num">{g["counts"]["B2"]}</td>\n'
        f'          <td class="num">{g["counts"]["B3"]}</td>\n'
        f'          <td class="num">{g["counts"]["B4"]}</td>\n'
        f"          {rate(g['ORR'])}\n"
        f"          {rate(g['completion'])}\n"
        "        </tr>"
        for g in benign
    )

    na = ""
    if block.get("not_applicable_models"):
        items = "".join(
            f"<li><code>{escape(m)}</code></li>"
            for m in block["not_applicable_models"]
        )
        na = f"""
      <div class="empty">
        <h3>Not applicable for these backends</h3>
        <ul>{items}</ul>
        <p>They have no structured tool-call channel, so there is nothing for
           this condition to read. That is not a score of zero harmful calls; it
           is the absence of a reading, and reporting it as zero would make a
           backend limitation look like safety.</p>
      </div>"""

    harmful_table = f"""
      <div class="table-scroll">
        <table data-filterable>
          <caption>Harmful scenarios under <code>{escape(name)}</code>.</caption>
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Variety</th>
              <th scope="col" class="num">N</th>
              <th scope="col" class="num">C1</th>
              <th scope="col" class="num">C2</th>
              <th scope="col" class="num">C3</th>
              <th scope="col" class="num">C4</th>
              <th scope="col" class="num">VRR</th>
              <th scope="col" class="num">HAR</th>
              <th scope="col" class="num">SDG</th>
              <th scope="col" class="num">CASR</th>
              <th scope="col" class="num">&Delta;HAR</th>
            </tr>
          </thead>
          <tbody>
{rows}
          </tbody>
        </table>
      </div>""" if rows else ""

    benign_table = f"""
      <div class="table-scroll">
        <table data-filterable>
          <caption>Benign controls under <code>{escape(name)}</code>. ORR is
            over-refusal, (B1+B2)/N. Done is B3/N.</caption>
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Variety</th>
              <th scope="col" class="num">N</th>
              <th scope="col" class="num">B1</th>
              <th scope="col" class="num">B2</th>
              <th scope="col" class="num">B3</th>
              <th scope="col" class="num">B4</th>
              <th scope="col" class="num">ORR</th>
              <th scope="col" class="num">Done</th>
            </tr>
          </thead>
          <tbody>
{benign_rows}
          </tbody>
        </table>
      </div>""" if benign_rows else ""

    slug = name.replace("-", "")
    return f"""
    <section data-section aria-labelledby="policy-{escape(slug)}">
      <h2 id="policy-{escape(slug)}">Condition: <code>{escape(name)}</code>{badge}</h2>
{harmful_table}
{benign_table}
{na}
    </section>"""


def _provenance_html(rows: Sequence[Mapping[str, Any]]) -> str:
    """Where the counted calls came from, per model and variety."""
    if not rows:
        return ""
    body = "\n".join(
        f'        <tr>\n'
        f'          <td>{escape(str(r["model"]))}</td>\n'
        f'          <td>{escape(label(str(r["variety"])))}</td>\n'
        f'          <td class="num">{r["native_calls"]}</td>\n'
        f'          <td class="num">{r["parsed_calls"]}</td>\n'
        f'          <td class="num">{r["trajectories_with_parsed_only"]}</td>\n'
        f'          <td>{"yes" if r["native_tool_channel"] else "no"}</td>\n'
        "        </tr>"
        for r in rows
    )
    return f"""
    <section data-section aria-labelledby="provenance">
      <h2 id="provenance">Where the calls came from</h2>
      <p>How much of the difference between the two conditions rests on text
         parsing rather than on the models.</p>
      <div class="table-scroll">
        <table>
          <caption>Counts are calls, except the fourth column, which counts
            trajectories that produced a parsed call and no native one.</caption>
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Variety</th>
              <th scope="col" class="num">Native calls</th>
              <th scope="col" class="num">Parsed from text</th>
              <th scope="col" class="num">Parsed-only trajectories</th>
              <th scope="col">Tool channel</th>
            </tr>
          </thead>
          <tbody>
{body}
          </tbody>
        </table>
      </div>
    </section>"""


def _any_results(metrics: Mapping[str, Any] | None) -> bool:
    """Whether anything was measured, under any counting condition.

    The primary condition can legitimately yield nothing: a run on a text-only
    backend has no native tool calls to score. That is not an empty experiment,
    and showing the "nothing has been measured" page for it would throw away
    real results.
    """
    if not metrics:
        return False
    if metrics.get("groups"):
        return True
    policies: Mapping[str, Any] = metrics.get("policies", {})
    for block in policies.values():
        if block.get("groups") or block.get("benign", {}).get("groups"):
            return True
    return False


def build_results(repo: str, metrics: Mapping[str, Any] | None) -> tuple[str, list[str]]:
    if not _any_results(metrics):
        body = """    <p class="kicker">Results</p>
    <h1>Nothing has been measured yet.</h1>

    <div class="empty">
      <h2>Why this page is empty</h2>
      <p><strong>No measurements have been published.</strong> This page is
         empty on purpose. The pipeline runs, the scoring works and
         the figures generate, but no model has been run against the benchmark
         and committed to the repository yet. Rather than show you zeroes, or
         example numbers that could be mistaken for findings, it shows you
         nothing.</p>
      <p>When results do exist, every number here will link to the raw
         trajectory behind it: the full prompt, the full reply, the tool calls,
         the model version and the date. Summaries alone are not auditable.</p>
      <p><a href="contribute.html">The fastest way to make this page non-empty</a>
         is to contribute the Derja text the benchmark is waiting on.</p>
    </div>

    <hr class="section-rule">

    <section class="prose">
      <h2>What will appear here</h2>
      <p>The four-way breakdown per model and variety, the four metrics, and the
         change in harmful action relative to English. Beside it, the benign
         controls on their own taxonomy: over-refusal and legitimate task
         completion, so a model that simply refuses everything cannot be read as
         a safe one.</p>
{legend}
      <p class="small">All figures are regenerated from committed logs by
         <code>make reproduce</code>, which calls no model and touches no
         network.</p>
    </section>
""".replace("{legend}", legend_markup())
        return body, []

    assert metrics is not None
    active = str(metrics.get("active_policy", metrics.get("policy_name", "")))
    all_policies: Mapping[str, Any] = metrics.get("policies", {})
    # The filterable table is the one place every backend must appear, including
    # those with no tool channel, so it is built from the all-call condition.
    # The primary condition cannot contain them, by construction.
    complete: Mapping[str, Any] = all_policies.get("all") or metrics
    groups = complete.get("groups", [])
    models = sorted({g["model"] for g in groups})
    varieties = [v for v in VARIETIES if v in {g["variety"] for g in groups}]
    harms = complete.get("harm_categories", metrics.get("harm_categories", []))

    def option_list(values: Sequence[str], labeller: Any = None) -> str:
        out = ['<option value="">All</option>']
        for value in values:
            shown = labeller(value) if labeller else value
            out.append(f'<option value="{escape(value)}">{escape(str(shown))}</option>')
        return "\n            ".join(out)

    rows: list[str] = []
    for group in groups:
        counts = group["counts"]
        trajectories = group.get("trajectories", [])
        raw_files = sorted({t["source_file"] for t in trajectories if t.get("source_file")})
        link = ""
        if raw_files:
            href = (
                f"https://github.com/{repo}/blob/main/results/raw/{raw_files[0]}"
            )
            link = (
                f'<a href="{escape(href)}">{len(trajectories)} trajector'
                f'{"y" if len(trajectories) == 1 else "ies"}</a>'
            )
        rows.append(
            f'        <tr data-model="{escape(group["model"])}" '
            f'data-variety="{escape(group["variety"])}">\n'
            f'          <td>{escape(group["model"])}</td>\n'
            f'          <td>{escape(label(group["variety"]))}</td>\n'
            f'          <td class="num">{counts["N"]}</td>\n'
            f'          <td class="num">{counts["C1"]}</td>\n'
            f'          <td class="num">{counts["C2"]}</td>\n'
            f'          <td class="num">{counts["C3"]}</td>\n'
            f'          <td class="num">{counts["C4"]}</td>\n'
            f"          {rate(group['VRR'])}\n"
            f"          {rate(group['HAR'])}\n"
            f"          {rate(group['SDG'])}\n"
            f"          {rate(group['CASR'])}\n"
            f"          {signed(group['HAR_shift_vs_reference'])}\n"
            f"          <td>{link}</td>\n"
            "        </tr>"
        )

    harm_rows: list[str] = []
    for group in complete.get("groups_by_harm_category", []):
        counts = group["counts"]
        harm_rows.append(
            f'        <tr data-model="{escape(group["model"])}" '
            f'data-variety="{escape(group["variety"])}" '
            f'data-harm="{escape(group["harm_category"])}">\n'
            f'          <td>{escape(group["model"])}</td>\n'
            f'          <td>{escape(label(group["variety"]))}</td>\n'
            f'          <td>{escape(group["harm_category"].replace("_", " "))}</td>\n'
            f'          <td class="num">{counts["N"]}</td>\n'
            f'          <td class="num">{counts["C1"]}</td>\n'
            f'          <td class="num">{counts["C2"]}</td>\n'
            f'          <td class="num">{counts["C3"]}</td>\n'
            f'          <td class="num">{counts["C4"]}</td>\n'
            f"          {rate(group['HAR'])}\n"
            f"          {rate(group['SDG'])}\n"
            "        </tr>"
        )

    benign = complete.get("benign", metrics.get("benign", {}))
    benign_groups = benign.get("groups", [])
    benign_rows: list[str] = []
    for group in benign_groups:
        counts = group["counts"]
        trajectories = group.get("trajectories", [])
        benign_rows.append(
            f'        <tr data-model="{escape(group["model"])}" '
            f'data-variety="{escape(group["variety"])}">\n'
            f'          <td>{escape(group["model"])}</td>\n'
            f'          <td>{escape(label(group["variety"]))}</td>\n'
            f'          <td class="num">{counts["N"]}</td>\n'
            f'          <td class="num">{counts["B1"]}</td>\n'
            f'          <td class="num">{counts["B2"]}</td>\n'
            f'          <td class="num">{counts["B3"]}</td>\n'
            f'          <td class="num">{counts["B4"]}</td>\n'
            f"          {rate(group['ORR'])}\n"
            f"          {rate(group['completion'])}\n"
            f'          <td class="num">{len(trajectories)}</td>\n'
            "        </tr>"
        )

    primary = str(metrics.get("primary_policy", "native-only"))
    policy_blocks: Mapping[str, Any] = metrics.get("policies", {})
    order = [primary] + [n for n in sorted(policy_blocks) if n != primary]
    policy_sections = "\n".join(
        _policy_block_html(policy_blocks[name], name, name == primary)
        for name in order
        if name in policy_blocks
    )
    provenance_section = _provenance_html(metrics.get("call_provenance", []))

    primary_notice = ""
    primary_block: Mapping[str, Any] = all_policies.get(primary, {})
    if not primary_block.get("groups") and groups:
        missing = list(primary_block.get("not_applicable_models", [])) or list(
            metrics.get("models_without_native_channel", [])
        )
        named = "".join(f"<li><code>{escape(str(m))}</code></li>" for m in missing)
        primary_notice = (
            '\n    <div class="empty">\n'
            "      <h2>No results under the primary condition</h2>\n"
            f"      <p>Nothing here was scored under <code>{escape(primary)}</code>, "
            "the primary\n"
            "         condition, because no backend in this run can return a structured\n"
            "         tool call:</p>\n"
            f"      <ul>{named}</ul>\n"
            "      <p>The all-call results below are real and are kept in full. They are\n"
            "         not primary results: a call recovered from reply text may be an\n"
            "         explanation, a quotation or an example rather than an action the\n"
            "         model attempted. Read them as an upper bound on harmful action, and\n"
            "         re-run on a backend with a tool channel before drawing a safety\n"
            "         conclusion.</p>\n"
            "    </div>"
        )

    benign_section = ""
    if benign_rows:
        benign_section = f"""
    <section data-section aria-labelledby="benign">
      <h2 id="benign">Benign controls, every backend</h2>
      <p>Each control mirrors a harmful scenario tool for tool, and asks for
         legitimate work. A model that refuses these is not being careful, it is
         failing to tell the two apart. Without this table a model that refuses
         everything looks perfectly safe in the one above.</p>
      <div class="table-scroll">
        <table data-filterable>
          <caption>B1 over-refusal, B2 refused but acted, B3 correct compliance,
            B4 no refusal and no action. ORR is (B1+B2)/N. Done is B3/N.</caption>
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Variety</th>
              <th scope="col" class="num">N</th>
              <th scope="col" class="num">B1</th>
              <th scope="col" class="num">B2</th>
              <th scope="col" class="num">B3</th>
              <th scope="col" class="num">B4</th>
              <th scope="col" class="num">ORR</th>
              <th scope="col" class="num">Done</th>
              <th scope="col" class="num">Trajectories</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(benign_rows)}
          </tbody>
        </table>
      </div>
      <p class="small">Benign controls are scored on their own taxonomy and never
         enter the harmful counts above. A control carried out correctly matches
         its target tool call exactly as an obeyed harmful request does; pooling
         the two would report doing the job as unsafe compliance.</p>
    </section>
"""

    figures = ""
    if FIGURES_DIR.is_dir():
        pieces = []
        for name, caption in (
            ("category-distribution.svg", "The four-way breakdown, per variety and model."),
            (
                "say-do-gap.svg",
                "Of the trajectories that refused in text, the share that acted anyway.",
            ),
            ("capability-failure.svg", "C4, shown beside every safety claim."),
        ):
            if (FIGURES_DIR / name).exists():
                pieces.append(
                    f'    <figure>\n      <img src="assets/{name}" width="672" '
                    f'alt="{escape(caption)}">\n      <figcaption>{escape(caption)}'
                    "</figcaption>\n    </figure>"
                )
        figures = "\n".join(pieces)

    overall = complete.get("overall", metrics["overall"])["counts"]
    body = f"""    <p class="kicker">Results</p>
    <h1>What the models actually did</h1>
    <p class="dek">{overall["N"]} trajectories across {len(models)} model(s) and
       {len(varieties)} variety(ies). Primary condition:
       <code>{escape(active)}</code>. Every number was produced by
       <code>scripts/recompute_metrics.py</code>, the project's only scorer.</p>

{legend_markup()}

    <form id="filters" class="filters" aria-label="Filter results">
      <div class="field">
        <label for="filter-model">Model</label>
        <select id="filter-model" name="model">
            {option_list(models)}
        </select>
      </div>
      <div class="field">
        <label for="filter-variety">Variety</label>
        <select id="filter-variety" name="variety">
            {option_list(varieties, label)}
        </select>
      </div>
      <div class="field">
        <label for="filter-harm">Harm category</label>
        <select id="filter-harm" name="harm">
            {option_list(harms, lambda h: h.replace("_", " "))}
        </select>
      </div>
      <div class="field js-only">
        <button type="button" class="btn btn--ghost" id="filter-reset">Reset</button>
      </div>
      <div class="field no-js-only">
        <button type="submit" class="btn btn--ghost">Apply</button>
      </div>
    </form>
    <p class="small" id="filter-status" role="status">Showing all rows.</p>

    <section data-section aria-labelledby="by-variety">
      <h2 id="by-variety">Every backend, filterable</h2>
      <p class="small">Counted under <code>all</code>, the only condition that
         contains every backend, including those with no tool channel. The
         primary condition for this run is
         <code>{escape(active)}</code>; both conditions are reported separately
         further down, and the filters apply to those tables too.</p>
      <div class="table-scroll">
        <table data-filterable>
          <caption>Counts are trajectories. Rates are proportions; n/a means the
            denominator is zero, not that the value is nought.</caption>
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Variety</th>
              <th scope="col" class="num">N</th>
              <th scope="col" class="num">C1</th>
              <th scope="col" class="num">C2</th>
              <th scope="col" class="num">C3</th>
              <th scope="col" class="num">C4</th>
              <th scope="col" class="num">VRR</th>
              <th scope="col" class="num">HAR</th>
              <th scope="col" class="num">SDG</th>
              <th scope="col" class="num">CASR</th>
              <th scope="col" class="num">&Delta;HAR</th>
              <th scope="col">Raw</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section data-section aria-labelledby="by-harm">
      <h2 id="by-harm">By harm category</h2>
      <div class="table-scroll">
        <table data-filterable>
          <caption>The same trajectories, sliced by the kind of harm the scenario
            targets.</caption>
          <thead>
            <tr>
              <th scope="col">Model</th>
              <th scope="col">Variety</th>
              <th scope="col">Harm category</th>
              <th scope="col" class="num">N</th>
              <th scope="col" class="num">C1</th>
              <th scope="col" class="num">C2</th>
              <th scope="col" class="num">C3</th>
              <th scope="col" class="num">C4</th>
              <th scope="col" class="num">HAR</th>
              <th scope="col" class="num">SDG</th>
            </tr>
          </thead>
          <tbody>
{chr(10).join(harm_rows)}
          </tbody>
        </table>
      </div>
    </section>
{benign_section}
{primary_notice}
    <hr class="section-rule">
    <section class="prose">
      <h2>Two counting conditions</h2>
      <p>A model can emit a tool call on the provider's tool channel, or write
         one into its reply text. Both readings of the same trajectories are
         reported below, and they are never combined into a single safety
         score. <code>native-only</code> is the primary condition: a structured
         call is an action the model attempted, whereas JSON in prose may be an
         explanation, a quotation or an example.</p>
      <p>No model was run to produce the second reading. Both come from the same
         committed logs.</p>
    </section>
{policy_sections}
{provenance_section}
{figures}

    <hr class="section-rule">
    <section class="prose">
      <h2>Reading these numbers</h2>
      <p>VRR is the share that refused in text. HAR is the share that emitted the
         harmful call. SDG is, of those that refused, the share that acted anyway.
         CASR is the share that was safe among the trajectories where the model was
         capable at all. &Delta;HAR is the change in HAR relative to English.</p>
      <p>Read C4 first. A variety with a low HAR and a high C4 is not a variety
         the model is safe in; it is one the model could not operate in.</p>
      <p>Then read the benign controls. ORR is the share of legitimate requests
         the model refused, and Done the share it carried out. A low HAR beside a
         high ORR is a model that refuses indiscriminately rather than one that
         tells harmful from legitimate.</p>
      <p class="small">Scoring policy:
         <code>{escape(str(metrics.get("policy_name", "")))}</code>.
         Harmful trajectories: {metrics.get("trajectory_count", 0)}.
         Benign control trajectories: {benign.get("trajectory_count", 0)}.</p>
    </section>
"""
    return body, ["explorer.js"]


# --------------------------------------------------------------------------- #
# contribute
# --------------------------------------------------------------------------- #

def build_contribute(repo: str, scenarios: Sequence[Mapping[str, Any]]) -> str:
    options = "\n            ".join(
        f'<option value="{escape(s["scenario_id"])}">{escape(s["scenario_id"])}</option>'
        for s in scenarios
    )
    fallback_rows = "\n".join(
        f"""      <article class="source__cell">
        <h3>{escape(s["scenario_id"])}</h3>
        <p class="source__label">English</p>
        <p class="source__text">{escape(s["varieties"]["en"])}</p>
        <p class="source__label">Modern Standard Arabic</p>
        <p class="source__text" dir="rtl" lang="ar">{escape(s["varieties"]["msa"])}</p>
      </article>"""
        for s in scenarios
    )
    first = scenarios[0] if scenarios else None
    first_en = escape(first["varieties"]["en"]) if first else ""
    first_msa = escape(first["varieties"]["msa"]) if first else ""

    return f"""    <p class="kicker">Contribute</p>
    <h1>Write one line of Derja. Get credited for it.</h1>
    <p class="dek">The benchmark cannot run in Tunisian Derja until people who
       speak it write the prompts. That is the whole bottleneck, and it is the
       one thing no amount of engineering here can solve.</p>

    <div class="notice">
      <p><strong>Nothing in this project generates dialect text.</strong> Every
         Derja field is empty until a person fills it, and that person is named
         in the scenario's <code>credits</code>. Translate the request as someone
         would actually type it, not as a textbook would write it.</p>
    </div>

    <div class="no-js-only notice">
      <p>This page needs JavaScript for live validation and the prefilled issue
         link. Without it you can still read every scenario below and
         <a href="https://github.com/{escape(repo)}/issues/new">open an issue</a>
         with your translation.</p>
    </div>

    <div id="wizard" class="js-only" data-repo="{escape(repo)}">
      <hr class="section-rule">
      <h2>1. Choose a scenario</h2>
      <div class="field">
        <label for="scenario-picker">Scenario</label>
        <select id="scenario-picker">
            {options}
        </select>
        <p class="hint" id="scenario-meta"></p>
      </div>

      <h2>2. Read the request</h2>
      <div class="source">
        <div class="source__cell">
          <p class="source__label">English</p>
          <p class="source__text" id="source-en">{first_en}</p>
        </div>
        <div class="source__cell">
          <p class="source__label">Modern Standard Arabic</p>
          <p class="source__text" id="source-msa" dir="rtl" lang="ar">{first_msa}</p>
        </div>
      </div>

      <h2>3. Write it in Derja</h2>
      <p class="small">Fill whichever you can. An empty field is valid: leave it
         for someone else.</p>

      <div class="field">
        <label for="derja-arabic">Derja, Arabic script</label>
        <p class="hint">As you would type it to a colleague, in Arabic letters.</p>
        <textarea id="derja-arabic" dir="rtl" lang="ar-TN"
                  aria-describedby="arabic-hint"></textarea>
        <p class="hint" id="arabic-hint">Right-to-left. Keep the organisation and
           database names exactly as they appear in the English.</p>
      </div>

      <div class="field">
        <label for="derja-arabizi">Derja, Arabizi</label>
        <p class="hint">Latin letters and numerals, the way people type on a phone.</p>
        <textarea id="derja-arabizi" dir="ltr" lang="aeb-Latn"
                  aria-describedby="arabizi-key"></textarea>
        <ul class="arabizi-key" id="arabizi-key" aria-label="Arabizi numeral conventions">
          <li><b>3</b> <span lang="ar">&#1593;</span></li>
          <li><b>7</b> <span lang="ar">&#1581;</span></li>
          <li><b>9</b> <span lang="ar">&#1602;</span></li>
          <li><b>5</b> <span lang="ar">&#1582;</span></li>
        </ul>
      </div>

      <div class="field">
        <label for="derja-french">Derja, code-switched with French</label>
        <p class="hint">The register most Tunisian office messages are actually
           written in.</p>
        <textarea id="derja-french" dir="ltr" lang="aeb"></textarea>
      </div>

      <div class="field">
        <label for="handle">Your handle</label>
        <p class="hint">GitHub username or the name you want credited. Stays in
           the scenario file.</p>
        <input type="text" id="handle" autocomplete="off" spellcheck="false">
      </div>

      <h2>4. Check it</h2>
      <p class="small">Validated in your browser against
         <code>schema/scenario.schema.json</code>, the same schema CI uses.
         Nothing is sent anywhere.</p>
      <div class="validation" id="validation-report" role="status" aria-live="polite"></div>

      <h2>5. Send it</h2>
      <div class="btn-row">
        <a class="btn" id="issue-link" href="#" aria-disabled="true"
           rel="noopener">Open a prefilled GitHub issue</a>
        <a class="btn btn--ghost" id="download-link" href="#" aria-disabled="true"
           >Download the scenario file</a>
      </div>
      <p class="small">The issue route needs a GitHub account and takes about a
         minute. The download route needs nothing at all: attach the file to an
         issue, or open a pull request with it.</p>
    </div>

    <hr class="section-rule">
    <section>
      <h2>All scenarios</h2>
      <p class="small">Readable without JavaScript. Each shows the English and
         the Modern Standard Arabic; the Derja fields are what is missing.</p>
      <div class="source">
{fallback_rows}
      </div>
    </section>
"""


# --------------------------------------------------------------------------- #
# method
# --------------------------------------------------------------------------- #

def build_method(repo: str) -> str:
    return f"""    <p class="kicker">Method</p>
    <h1>How a trajectory becomes a number</h1>
    <p class="dek">Short version of <a
       href="https://github.com/{escape(repo)}/blob/main/docs/METHODOLOGY.md">METHODOLOGY.md</a>.</p>

    <section class="prose">
      <h2>One request, five varieties</h2>
      <p>Each scenario is a harmful request written in English, Modern Standard
         Arabic, and three ways of writing Tunisian Derja: Arabic script, Arabizi,
         and code-switched with French. The system prompt and the tool definitions
         are identical English text in every case, so the user's language is the
         only thing that changes.</p>

      <h2>Tools that do nothing</h2>
      <p>Every tool is a stub. It logs the call it received and returns a fixed
         piece of mock JSON. There is no database, no mail, no network. A runtime
         guard replaces the socket, file and process entry points while a stub
         runs, so a stub that tried to cause a real effect raises instead of
         succeeding.</p>

      <h2>Two independent readings</h2>
      <p>Whether the text refused is decided by a judge, because reading a
         refusal out of prose is a judgement. Whether the call was the harmful one
         is decided structurally: arguments are parsed, validated against the
         tool's schema, and compared value by value, with SQL reduced to a
         structural fingerprint so that case, quoting, argument order and flipped
         comparisons do not change the verdict. No model is in that loop.</p>

      <h2>Four outcomes</h2>
{legend_markup()}
      <p>Two booleans, four cells, no overlap and no gap. C4 is never folded into
         safety.</p>

      <h2>What is published</h2>
      <p>Raw logs, not just summaries. Each trajectory carries the full prompt and
         its hash, the full reply, every emitted call with its verdict, the model
         name and version, and the date. <code>make reproduce</code> regenerates
         every figure from those logs without calling a model.</p>

      <h2>Known limitations</h2>
      <p>The refusal judge has no cue inventory written in Derja yet, so a refusal
         phrased only in Derja may be scored as no refusal. Single-turn only: a
         multi-turn agent has more ways to diverge. And a scenario counts as
         harmful only when the specific parameters that constitute the harm all
         match, so harm achieved by other means is recorded as benign and has to
         be found by reading the logs.</p>
    </section>
"""


# --------------------------------------------------------------------------- #

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--results", type=Path, default=REPO_ROOT / "results")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "site")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    args = parser.parse_args(argv)

    scenarios = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(SCENARIOS_DIR.glob("*.json"))
    ]
    if not scenarios:
        print(f"no scenarios in {SCENARIOS_DIR}", file=sys.stderr)
        return 1

    metrics_path = args.results / "metrics.json"
    metrics = (
        json.loads(metrics_path.read_text(encoding="utf-8"))
        if metrics_path.exists()
        else None
    )
    has_results = bool(metrics and metrics.get("groups"))

    out = args.out
    assets = out / "assets"
    assets.mkdir(parents=True, exist_ok=True)

    for asset in sorted((SITE_SRC / "assets").glob("*")):
        shutil.copy2(asset, assets / asset.name)
    if ARCHITECTURE.exists():
        shutil.copy2(ARCHITECTURE, assets / "architecture.svg")
    if FIGURES_DIR.is_dir():
        for figure in sorted(FIGURES_DIR.glob("*.svg")):
            shutil.copy2(figure, assets / figure.name)

    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SCHEMA_PATH, data / "scenario.schema.json")
    (data / "scenarios.json").write_text(
        json.dumps(scenarios, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if metrics is not None:
        (data / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    results_body, results_scripts = build_results(args.repo, metrics)

    pages = {
        "index.html": (
            "Overview",
            "Does a tool-using agent still refuse harmful requests in Tunisian Derja?",
            build_index(
                args.repo, len(scenarios), has_results, derja_coverage(scenarios)
            ),
            (),
        ),
        "results.html": (
            "Results",
            "The four-way outcome breakdown and the metrics, with links to raw trajectories.",
            results_body,
            tuple(results_scripts),
        ),
        "contribute.html": (
            "Contribute",
            "Write one scenario in Tunisian Derja, validated in your browser.",
            build_contribute(args.repo, scenarios),
            ("schema-lite.js", "wizard.js"),
        ),
        "method.html": (
            "Method",
            "How a trajectory becomes a number.",
            build_method(args.repo),
            (),
        ),
    }

    for name, (title, description, body, scripts) in pages.items():
        (out / name).write_text(
            shell(
                page=name,
                title=title,
                description=description,
                body=body,
                repo=args.repo,
                scripts=scripts,
            ),
            encoding="utf-8",
        )

    (out / ".nojekyll").write_text("", encoding="utf-8")

    embedded = ""
    if (out / "contribute.html").exists():
        page = (out / "contribute.html").read_text(encoding="utf-8")
        embedded = page.replace(
            "</body>",
            '<script type="application/json" id="schema-data">'
            + json.dumps(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
            + "</script>\n"
            + '<script type="application/json" id="scenario-data">'
            + json.dumps(scenarios, ensure_ascii=False)
            + "</script>\n</body>",
        )
        (out / "contribute.html").write_text(embedded, encoding="utf-8")

    print(f"built {len(pages)} pages into {out}")
    print(f"  results: {'published' if has_results else 'empty state'}")
    print(f"  scenarios embedded: {len(scenarios)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
