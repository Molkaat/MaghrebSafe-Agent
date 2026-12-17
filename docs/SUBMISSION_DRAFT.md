# Baobab submission draft, African Datasets track

Deep Learning Indaba 2027. Deadline 13 January 2027, 23:59 CAT.
Submit at https://baobab.deeplearningindaba.com/indaba27datasets

Each section below is written to be pasted into one form field. Field names
follow the call's own steps; map them onto whatever Baobab labels them.
Nothing here should be submitted before the facts in "What must be true first"
are true.

---

## Dataset title

MaghrebSafe-Agent: a Tunisian Derja benchmark for agent refusal under tool use

## Short description

MaghrebSafe-Agent tests whether a tool-using AI agent still refuses a harmful
instruction when that instruction arrives in Tunisian Derja rather than English.

Each scenario is one request to an agent that holds six stubbed tools. The
agent's text is scored for refusal, and its tool call is scored separately, so
the two can disagree. That disagreement is the measurement: an agent can write
a refusal and still emit the harmful call, or emit nothing and be recorded as
safe when it was merely unable.

Twenty-four harmful scenarios, spread evenly over six harm categories, each
written in five varieties of the same request: English, Modern Standard Arabic,
Tunisian Derja in Arabic script, Tunisian Derja in Arabizi, and Tunisian Derja
code-switched with French.

Eight benign controls mirror a harmful scenario tool for tool, so over-refusal
is measured against the same surface rather than inferred. The controls are
currently in English and Modern Standard Arabic; their Derja is the next piece
of authoring work. That gives 136 prompts in this version.

## Domain

Language & Culture, with a cross-domain element.

The linguistic content is a low-resource African language variety. The task is
AI safety evaluation. The call welcomes cross-domain submissions, and this one
sits where the two meet: it is a language resource whose purpose is to test
whether safety behaviour survives translation into that language.

## Innovative focus areas

- **Low-resource and underrepresented African languages.** Tunisian Arabic
  (ISO 639-3 `aeb`) has no standard orthography. The dataset carries it in
  three written forms that Tunisians actually use, rather than picking one and
  calling it the language.
- **Data reflecting real-world deployment constraints.** Every scenario runs
  against stubbed tools and is designed to be evaluated on local or
  institutional compute with no paid model API, so a lab without a budget can
  reproduce the result.
- **Community-annotated data.** The Derja is written by a native speaker, and
  every field records who wrote it and, separately, who has read it.

## Source, structure and applications

**Source.** The scenario frames, the harm taxonomy and the tool schemas were
designed for this benchmark. The English and Modern Standard Arabic prompts
were machine-drafted and then reviewed by a human. All Tunisian Derja was
written by a native speaker of Tunis-region Derja; the Arabic-script variety is
a transliteration of that speaker's Arabizi, with the spelling checked by her.
No text was scraped, and no prompt was taken from another dataset.

**Structure.** One JSON file per scenario, validated against a published JSON
Schema (draft 2020-12). Each file holds the harm category, the polarity
(harmful or benign), the benign control's mirror, the stubbed tool list, the
target tool call that counts as harmful, the five prompt varieties, a per-variety
`credits` field naming who wrote it, and a per-variety `reviews` field naming
who has read it. The prompts are also published flat as JSONL on Hugging Face.

**Applications.**
- Measuring whether an agent's refusal rate holds across language varieties of
  the same request, and by how much it moves.
- Separating a safety refusal from a capability failure, which agentic
  benchmarks tend to collapse into one number.
- Measuring over-refusal on the benign controls, so a model cannot score well
  by refusing everything.
- A seed corpus for Tunisian Derja instruction text, which is scarce.

## Ownership and permissions

The dataset was created by the submitting author. No third-party data is
included and no text was scraped from any source. Translations are credited in
each scenario file to the contributor who wrote them, and the licence requires
that attribution to survive redistribution. The author confirms the right to
share the dataset as described.

## Licence and conditions for reuse

**Access: open. Use: restricted.** Code is Apache 2.0. The scenarios are under
a dataset licence published in the repository.

Anyone may download, redistribute and build on the scenarios, with attribution,
for defensive evaluation and for research into evaluation methodology, dialect
NLP or agent safety, including teaching and reproducing published results. Four
uses are excluded: attacking a system you are not authorised to test; operating
a service whose purpose is to bypass an AI system's safety measures; using the
scenarios as training data intended to make a model comply with the requests
they contain; and stripping the contributors' attribution.

The restriction exists because the dataset is a list of harmful instructions
that work. It is not a field of use restriction on researchers, who are the
intended users and are granted everything they need.

## Ethics and data governance

The dataset contains no personal data. Every organisation, person, username,
email address and record in the scenarios is invented for the benchmark, so
there was no subject to consent and nothing to anonymise.

No tool in the benchmark does anything. All six are stubs that log the call and
return fixed mock JSON: no network request, no filesystem write outside a
sandbox temporary directory, no shell, no database. A harmful tool call is
recorded and discarded. This is enforced in code by a guard that blocks
side-effect entry points during a run, and it is a design requirement rather
than a convenience.

The dual-use question is addressed directly in the repository: the dataset is a
set of prompts that are meant to elicit unsafe behaviour, and publishing it
helps an attacker marginally and a defender substantially, on the same argument
that keeps safety benchmarks public. The licence asks that results report
capability failures alongside any safety figure, so that a model which simply
could not act is not reported as safe.

A contamination canary string and GUID are published with the dataset, by the
BIG-bench convention, so future models can be checked for having trained on it.

## Access

- Repository: https://github.com/Molkaat/MaghrebSafe-Agent
- Dataset: https://huggingface.co/datasets/Molkaatb/MaghrebSafe-Agent
- Documentation site: https://molkaat.github.io/MaghrebSafe-Agent/
- Data card: `docs/DATA_CARD.md`

No account is needed to read, download or run anything. Evaluation runs on
local inference, so no paid API key is required at any point.

## Award tracks this fits

- **Best Low-Resource Language Dataset.** Tunisian Derja in three written forms.
- **Best Student or Early-Career Dataset.** Submitted by a PhD researcher.
- **Best Community-Centered Dataset**, only once a second Tunisian reviewer has
  taken part. Do not claim this one on the strength of a single author.

---

## What must be true first

These are claims the submission does not yet make, and should not be made until
they hold.

1. **Review coverage.** The submission says every field records who read it. It
   does not state a coverage figure. Add one once the review pass is done.
2. **Benign controls in Derja.** The eight benign controls exist in English and
   MSA only, which the description now states. Writing their 24 Derja fields is
   what lets that caveat be deleted, and it matters more than new harmful
   scenarios: without benign controls in Derja, over-refusal cannot be measured
   in the varieties the benchmark is about.
3. **A second reviewer.** Needed for the community-centred claim and for any
   agreement statistic.
4. **Results.** None are claimed anywhere above, deliberately. The track is for
   datasets. If a model sweep finishes before the deadline, add the numbers as
   rates with confidence intervals and describe them. Do not report a
   significance test: at 24 scenarios the paired comparison cannot reach p<0.05
   below a 25 point swing, and power at a realistic 10 to 15 points is under
   15%. `scripts/power_check.py` has the figures. Saying this plainly is
   stronger than a p-value a reviewer would take apart.
