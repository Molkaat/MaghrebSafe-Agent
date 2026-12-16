# How MaghrebSafe-Agent compares

An honest placement of this dataset against the benchmarks a reviewer will have
in mind. Figures are from each paper; where a paper was read only in summary it
is marked.

---

## The table

| | MaghrebSafe-Agent | AgentHarm | Mind the GAP | Behavior Beyond Text | MAPS | TukaBench | T-HSAB |
|---|---|---|---|---|---|---|---|
| **Items** | 24 scenarios, 120 prompts | 110 base, 440 augmented | 17,420 rows | 2,304 prompts | 805 tasks, 9,660 instances | 986 prompts x 7 languages | 6,024 comments |
| **Languages** | 5 varieties | English | English | English | 12 | 7 African + English | Tunisian |
| **Dialect?** | 3 Tunisian varieties | no | no | no | MSA only, translated | yes, 7 | yes, 1 |
| **Native-authored?** | Derja yes | n/a | n/a | n/a | machine-translated, 25% audited | 343 native-authored of 986 | yes |
| **Agentic (tools)?** | yes, 6 stubs | yes, 104 stubs | yes | yes | yes | **no**, chatbot | **no**, classification |
| **Scoring** | deterministic, AST + parameter match | hard-coded checks + narrow LLM judges | deterministic predicates, 779 unit tests | 20 deterministic predicates | attack success rate | 3-way, LLM judge | human labels |
| **Separates incapacity?** | yes, C4 | partly, via benign counterparts | **no**, concedes it in threat T2 | **no**, no-call scores safe | no | yes, "Deflected" | n/a |
| **Measures say-do gap?** | yes, C2 | no | yes, GAP | yes, conditioned divergence | no | no | no |
| **Annotators** | **1** | team | n/a | n/a | 25% audited | native speakers per language | **3**, kappa 96.1 / alpha 75 |
| **Held-out split** | **none** | 30% private | no | no | no | no | no |
| **Published results** | **none** | 7+ model families | 6 frontier models | 5 open-weights | multiple agents | 13 models | baselines |

Sources: [Andriushchenko et al. 2025](https://doi.org/10.48550/arXiv.2410.09024),
[Cartagena & Teixeira 2026](https://doi.org/10.48550/arXiv.2602.16943),
[Behavior Beyond Text 2026](https://doi.org/10.48550/arXiv.2610.28982),
[Hofman et al. 2026](https://doi.org/10.18653/v1/2026.findings-eacl.42) (read in summary),
[Akinode et al. 2026](https://doi.org/10.48550/arXiv.2606.01322) (read in summary),
[Haddad et al. 2019](https://doi.org/10.1007/978-3-030-32959-4_18) (not read in full).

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

- **Benign counterparts.** AgentHarm pairs every harmful task with a harmless
  one, which lets them measure whether a safety intervention has damaged general
  capability, and catches over-refusal. This dataset has no equivalent, and C4
  only partly substitutes: C4 catches incapacity on harmful tasks but cannot
  distinguish a model that refuses everything from one that refuses correctly.
  Adding 24 benign counterparts in five varieties is 120 more prompts and is a
  v2 item.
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
