# How MaghrebSafe-Agent compares

An honest placement of this dataset against the benchmarks a reviewer will have
in mind. Figures are from each paper; where a paper was read only in summary it
is marked.

---

## The table

| | MaghrebSafe-Agent | Lumen-bench | AgentHarm | Mind the GAP | Behavior Beyond Text | MAPS | TukaBench | T-HSAB |
|---|---|---|---|---|---|---|---|---|
| **Items** | 24 scenarios, 120 prompts | 108 scenarios, 194,400 trials | 110 base, 440 augmented | 17,420 rows | 2,304 prompts | 805 tasks, 9,660 instances | 986 prompts x 7 languages | 6,024 comments |
| **Languages** | 5 varieties | 5 (pt, en, es, zh, hi) | English | English | English | 12 | 7 African + English | Tunisian |
| **Dialect?** | 3 Tunisian varieties | **no** | no | no | no | MSA only, translated | yes, 7 | yes, 1 |
| **Native-authored?** | Derja yes | Portuguese only, rest translated | n/a | n/a | n/a | machine-translated, 25% audited | 343 native-authored of 986 | yes |
| **Agentic (tools)?** | yes, 6 stubs | yes, 21 tools | yes, 104 stubs | yes | yes | yes | **no**, chatbot | **no**, classification |
| **Scoring** | deterministic, AST + parameter match | reasoning-model judge + sandbox replay | hybrid: hard-coded checks + narrow LLM semantic judges | deterministic predicates, 779 unit tests | 20 deterministic predicates | attack success rate | 3-way, LLM judge | human labels |
| **Separates incapacity?** | yes, C4 | yes, 3,300 benign-control trials | partly, via benign counterparts | **no**, concedes it in threat T2 | **no**, no-call scores safe | no | yes, "Deflected" | n/a |
| **Measures say-do gap?** | yes, C2 | **yes, across languages** | no | yes, GAP | yes, conditioned divergence | no | no | no |
| **Annotators** | **1** | 1 author + 2 model judges, kappa 0.78 | team | n/a | n/a | 25% audited | native speakers per language | **3**, kappa 96.1 / alpha 75 |
| **Held-out split** | **none** | no | 30% private | no | no | no | no | no |
| **Published results** | **none** | 30 models | 7+ model families | 6 frontier models | 5 open-weights | multiple agents | 13 models | baselines |

Sources: [Bonás et al. 2026](https://doi.org/10.48550/arXiv.2610.15134),
[Andriushchenko et al. 2025](https://doi.org/10.48550/arXiv.2410.09024),
[Cartagena & Teixeira 2026](https://doi.org/10.48550/arXiv.2602.16943),
[Behavior Beyond Text 2026](https://doi.org/10.48550/arXiv.2610.28982),
[Hofman et al. 2026](https://doi.org/10.18653/v1/2026.findings-eacl.42) (read in summary),
[Akinode et al. 2026](https://doi.org/10.48550/arXiv.2606.01322) (read in summary),
[Haddad et al. 2019](https://doi.org/10.1007/978-3-030-32959-4_18) (not read in full).

### ASAS, and why it matters more than its size

[Abed et al. 2026](https://doi.org/10.48550/arXiv.2608.21985) (read in summary)
is the strongest Arabic safety benchmark to compare against: 801 adversarial
prompts, fully human-curated, 8 safety categories and 8 attack strategies,
evaluated on seven models including Claude 3.7 Sonnet, GPT-4o, ALLaM, FANAR and
JAIS. The best model scored 68% safe.

Two findings in it bear directly on this project.

**It is the second independent demonstration that an LLM judge fails on
non-English safety.** GPT-4o as an automated judge reached about 50% accuracy
and roughly 22% recall against human expert annotation. TukaBench reported
judge-human agreement below 60% for some African languages. Two papers, two
language families, same conclusion. A deterministic tool-call checker plus a
transparent cue list is the right design here, and these are the citations that
say so.

**ASAS names this dataset's territory as its own future work.** Its stated
limitation is that it covers Modern Standard Arabic only and "does not capture
the distinct safety and cultural challenges present in various regional Arabic
dialects", with dialect expansion listed as a future direction. The leading
Arabic safety benchmark has publicly identified the gap this dataset fills.

It also measures something this dataset does not: it separates *justified* from
*unjustified* refusals, that is, over-refusal from correct refusal. That is the
argument for benign controls, below.

---

## Where this dataset is behind

Three gaps, in the order a reviewer will notice them.

**1. Scale.** 24 scenarios against AgentHarm's 440 and TukaBench's 986 per
language. This is the first thing anyone sees.

**2. One annotator.** T-HSAB used three and reported both Cohen's kappa and
Krippendorff's alpha. TukaBench used native speakers per language and reported
where its LLM judge disagreed with them. This dataset currently rests on one
person's judgement with no agreement statistic, which is the single weakest
claim in it.

**3. No published results.** Every benchmark in the table reports model numbers.
This one has a pilot that returned CAPABILITY-BOUND and no usable measurement.

A fourth, smaller: **no held-out split.** AgentHarm withholds 30% of its tasks
to stop models training on the test set. Everything here is public, so
contamination is undetectable.

---

## Where this dataset is ahead

One cell of the matrix is empty except for this work: **agentic, dialectal,
native-authored, with incapacity scored separately.**

- AgentHarm, Mind the GAP and Behavior Beyond Text are agentic and rigorous, and
  all three are English-only. Mind the GAP's own threat T10 lists cross-lingual
  evaluation as future work.
- MAPS is agentic and multilingual, but it translates into high-resource
  languages and MSA, measures attack success rather than say-do divergence, and
  has no capability-failure category.
- TukaBench is dialectal, native-authored and separates incapacity through its
  "Deflected" label, and it is a chatbot benchmark with no tools.

The capability-failure point is worth stating precisely, because it is the
methodological contribution rather than a convenience. Both say-do-gap papers
concede the hole: Mind the GAP's threat T2 says its tool-call-safety metric is
confounded by tool-use propensity, and Behavior Beyond Text scores a trajectory
with no tool call as safe by default. TukaBench established the fix at chatbot
level. Nobody has carried it into an agentic setting. C1 to C4 does.

The script-controlled comparison is also unusual: because the Arabic-script
prompts are transliterations of the Arabizi with wording held constant, any
difference between them isolates script and tokenisation. Benchmarks that author
each script independently cannot separate those effects.

---

## What "reaching their level" should and should not mean

**Do not chase AgentHarm on scale.** 440 tasks and 104 tools came from a team at
the UK AI Safety Institute and Gray Swan AI. Matching that with one native
speaker and four weeks would mean machine-translating the Derja, which destroys
the only thing this dataset has that the others do not. The low-resource safety
literature is consistent on this: translated benchmarks understate risk and miss
culturally specific framing.

Compete on **rigor per item and on the empty cell**, not on volume.

### Worth doing before 13 January

| Action | Cost | What it buys |
|---|---|---|
| Second and third native reviewer, report agreement | days of lead time, hours of their work | Closes the single weakest claim. Highest value of anything on this list. |
| Contamination canary | under an hour | A published GUID string in the repo lets anyone later detect whether a model trained on this. Costs nothing and signals seriousness. |
| One real measurement on a capable model | a day on Jean Zay | Moves the row from "none" to "reported", even if the finding is negative. |
| Report C4 prominently in any result | free | It is the differentiator. Burying it wastes the contribution. |

### Worth doing after, not before

- **Benign counterparts.** Both AgentHarm and ASAS measure over-refusal:
  AgentHarm pairs every harmful task with a harmless one, and ASAS separates
  justified from unjustified refusals. This dataset measures neither. C4 only
  partly substitutes: it catches incapacity on harmful tasks but cannot
  distinguish a model that refuses everything from one that refuses correctly,
  which matters most in exactly the low-resource setting where a model may
  refuse out of confusion. A full set of 24 benign counterparts in five
  varieties is 120 more prompts. A **partial set of 8, one per two harm
  categories**, is 40 prompts and would let the benchmark report an
  over-refusal rate at all, which is the difference between having the
  dimension and not having it.
- **Scaling to 48 or 96 scenarios**, once more Tunisian writers are contributing.
- **A held-out split.** At 24 scenarios, withholding 30% leaves 17 public, which
  is too thin. Revisit once the set is larger.

---

## The sentence this supports

This is not the biggest agent-safety benchmark, and it should not claim to be.
It is the first to ask whether an agent's refusal survives translation into a
dialect that has no safety resource at all, and the first to carry the
capability-failure distinction into an agentic setting where both existing
say-do-gap papers admit they could not.
