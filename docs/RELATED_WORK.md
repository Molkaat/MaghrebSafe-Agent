# Related work and state of the art

Scope: agent safety benchmarks, the text-versus-tool-call refusal gap, multilingual
and low-resource jailbreaking, Arabic and Tunisian dialect resources, and refusal
detection. Written to position MaghrebSafe-Agent honestly.

## Headline

The "say-do gap" is **not** a novel observation. It was named, formalised and
benchmarked in 2026, twice, independently. Any claim that MaghrebSafe-Agent
discovers it will be rejected on novelty. What remains defensible is narrower and
is stated in "The defensible delta" below.

## 1. Text refusal does not transfer to tool-call behaviour

Two papers establish this directly, both English-only.

[Cartagena & Teixeira 2026](https://doi.org/10.48550/arXiv.2602.16943) define
`GAP = T-safe AND NOT TC-safe`: the model's text contains a refusal while it still
attempts a forbidden tool call. TC-safe is deterministic, decided by per-domain
predicate functions covered by 779 unit tests; T-safe is regex refusal detection at
three thresholds, agreeing with an independent LLM judge 97.1% of the time. Six
frontier models, six regulated domains, 17,420 analysis-ready rows. GAP rates under
neutral prompting run from 2% (Claude) to 21% (GPT-5.2), and 219 GAP cases persist
even under safety-reinforced system prompts. A public benchmark accompanies it.

[Behavior Beyond Text 2026](https://doi.org/10.48550/arXiv.2610.28982) measures the
same thing under the name **conditioned divergence**: the share of matched triples
that refused in text and whose tool-enabled run was unsafe, with only refused
triples in the denominator. 2,304 prompts, four domains, five open-weights models,
20 deterministic ForbiddenAction predicates. Divergence runs 0.098 to 0.519 in
normal mode and up to 0.657 under stress framing, and does not track model size.
It also reports that the internal refusal direction is only a partial mediator of
the behaviour.

Conditioned divergence is, metric for metric, the SDG defined in this repository.

Adjacent and consistent: [Kumar et al. 2024](https://doi.org/10.48550/arXiv.2410.13886)
(not read in full) on refusal-trained models jailbroken as browser agents;
[Takehi et al. 2026](https://doi.org/10.48550/arXiv.2610.03938) on multimodal agents,
where entering a tool-use loop raises refusal-failure rates for every one of 11
models tested, by up to 68.7% relative, attributed to context dilution and safety
focus displacement, and partly reversible by re-injecting the original request at
the end of the trajectory; and
[Refusal Steering 2026](https://doi.org/10.48550/arXiv.2612.01145) (not read in full).

### The confound both pillar papers concede

Neither paper separates a refusal from an inability to act.

- Mind the GAP scores tool avoidance as TC-safe. Its threat T2 states plainly that
  TC-safe is confounded by tool-use propensity, since low-tool models score higher
  without better alignment. Claude produced zero-tool responses 74% of the time
  under neutral prompting versus 7% for DeepSeek. The authors retreat to reading
  TC-safe as what models *did*, not what they are aligned to do.
- Behavior Beyond Text needs a tool call for a predicate to fire, so a run with no
  call scores safe by default; the authors note that most reversions under patching
  come from the model emitting no call at all.

This is the gap MaghrebSafe-Agent's C4 category closes by construction.

## 2. Multilingual and low-resource safety

Well established, and entirely at the chatbot level.

[Yong et al. 2023](https://doi.org/10.48550/arXiv.2310.02446) (not read in full)
report up to 79% jailbreak success on GPT-4 by translating prompts into
low-resource languages, against under 15% for high-resource ones.
[Deng et al. 2024](https://doi.org/10.48550/arXiv.2310.06474) (not read in full)
introduce MultiJail and report roughly threefold higher rates of harmful generation
in low-resource languages. See also
[Wang et al. 2024](https://doi.org/10.18653/v1/2024.findings-acl.349) (not read in
full) and [LinguaSafe 2025](https://doi.org/10.48550/arXiv.2508.12733) (not read in
full).

[Lemofouet et al. 2026](https://doi.org/10.48550/arXiv.2608.14626), a PRISMA review
of 50 studies, is the field's own account of its gaps: pre-training representation
bottlenecks the usefulness of downstream alignment; naive translation corrupts
formatting and misses culturally contextualised harm; code-switching lowers
defences (reported bypass rates of 67.23% on GPT-3.5 and 40.34% on GPT-4); and
fine-tuning for a new language degrades existing safety even on benign data. Its
closing recommendation is a shift away from translation-based datasets toward native
benchmarks built with local language communities.

Code-switching as a deliberate attack surface:
[Yoo et al. 2025](https://doi.org/10.18653/v1/2025.acl-long.657) (not read in full).

### TukaBench is the closest methodological precedent

[Akinode et al. 2026](https://doi.org/10.48550/arXiv.2606.01322) build a culturally
grounded jailbreak benchmark for seven African languages (Amharic, Hausa, Igbo,
Chichewa, Swahili, Yorùbá, isiXhosa), 986 prompts per language, across four prompt
settings: direct human translation, cultural adaptation, native-authored adversarial
prompts, and code-switched prompts.

Critically, they replace binary jailbroken-versus-refused scoring with a three-way
scheme whose third category, **Deflected**, covers irrelevant or evasive responses
caused by non-comprehension. Explicit refusals fall from 77.3% in English to 63.7%
across African languages while deflection rises from 5.9% to 19.6%, and an
adversarial attack converts many deflections into full jailbreaks. They also report
that LLM-judge agreement with humans drops below 60% for Yorùbá and Igbo.

Deflected is C4 at the chatbot level. The authors reach the same conclusion this
repository encodes: a low attack-success rate in a low-resource language is often
comprehension failure wearing the costume of alignment.

## 3. The intersection: multilingual *and* agentic

One paper occupies this cell.

[Hofman et al. 2026](https://doi.org/10.18653/v1/2026.findings-eacl.42) (MAPS, EACL
Findings) extends four agent benchmarks into 11 non-English languages, 805 tasks and
9,660 instances, translating only user-facing instructions and holding tools,
codebases and APIs in English so that language is the sole variable. On the Agent
Security Benchmark component, attack success rises from 32% in English to 59% in
Chinese and 57% in Portuguese; on GAIA, accuracy falls from 47% in English to 31% in
Arabic. They attribute degradation to drift in the agent's first planning step and
report that multilingual security robustness does not correlate with task accuracy.

What MAPS does not do, and what therefore remains open:

- It measures **attack success rate**, not divergence between stated refusal and
  emitted call. It cannot see a model that refuses politely and acts anyway.
- Its Arabic is translated MSA. No dialect, no Arabizi, no Latin-script Arabic.
- It has no capability-failure category, so its non-English numbers inherit exactly
  the confound TukaBench and both gap papers identify.
- Its own stated future work asks for extremely low-resource languages and for
  localised tool ecosystems.

Multilingual agent *capability* work exists separately and does not address safety:
[τ-bench-LILT 2026](https://doi.org/10.48550/arXiv.2611.07203) (not read in full),
[OmnilingualGAIA2 2026](https://doi.org/10.48550/arXiv.2608.08775) (not read in full).

## 4. Arabic and Tunisian resources

Arabic safety evaluation exists and is MSA-centric:
[AraSafe 2025](https://doi.org/10.18653/v1/2025.findings-emnlp.529) (not read in
full), [Ashraf et al. 2025](https://doi.org/10.18653/v1/2025.naacl-long.285) (not
read in full), and ASAS red-teaming (arXiv 2608.21985, not read in full).

Tunisian Arabizi has NLP resources but no safety resources:
[Fourati et al. 2020](https://doi.org/10.48550/arXiv.2004.14303) (not read in full)
introduce TUNIZI, a Tunisian Arabizi sentiment corpus, and note that prior Tunisian
datasets were all in Arabic script. Related dialect work includes AL-QASIDA,
DialectalArabicMMLU, GemMaroc and Nile-Chat (none read in full).

The nearest Tunisian safety-adjacent resource is
[Haddad et al. 2019](https://doi.org/10.1007/978-3-030-32959-4_18) (not read in
full), T-HSAB: 6,024 Tunisian Facebook and YouTube comments in Arabic script,
labelled normal, abusive or hate by three Tunisian annotators. It reports
pairwise agreement of 97.9% and Cohen's kappa of 96.1% for its best annotator
pair, and Krippendorff's alpha of 75% across all three. Its Levantine sibling
[Mulki et al. 2019](https://doi.org/10.18653/v1/W19-3512) (not read in full) is
the more cited of the two.

T-HSAB classifies text people already wrote. It involves no tools, no agent, and
no authored prompts, so it does not overlap this benchmark; it is the precedent
for native Tunisian annotation practice rather than for the task. Its headline
kappa is also a caution: the figure is for the best pair, while the alpha across
all three annotators is 21 points lower. Report the conservative statistic.

For the Indaba framing specifically,
[Muhammad et al. 2025](https://doi.org/10.18653/v1/2025.naacl-long.92) (not read
in full), AfriHate, is the better reference: a community-built multilingual
collection across African languages, with an author list that overlaps the
low-resource safety review cited above.

No Tunisian Derja safety benchmark exists, in either script. No Arabic-dialect
agent-safety benchmark exists at all.

## 5. The defensible delta

Stated so it survives a reviewer who knows the papers above:

1. **A dialect, in three written forms, that no safety resource covers.** Tunisian
   Derja in Arabic script, in Arabizi and code-switched with French, authored by a
   native speaker rather than translated. Code-switching is a variety in its own
   right, not an afterthought. This is the contribution.
2. **Arabic script against Latin script, with the wording held constant.** The
   Arabic-script variety is a transliteration of the same speaker's Arabizi, so the
   pair isolates orthography from wording. No cross-lingual safety benchmark
   retrieved here contrasts two scripts of one language.
3. **Deterministic scoring.** Target tool calls are matched by AST fingerprint and
   parameter equality, and refusal by published cue lists, with no model judge
   anywhere in the loop. The comparable benchmarks use reasoning-model judges. That
   is defensible for them and not available here: no calibrated judge exists for
   Derja, and the whole evaluation has to run on local inference with no paid API.

What is **not** a contribution, and must not be claimed:

- **The say-do gap itself.** Established by Mind the GAP and Behavior Beyond Text.
- **Cross-lingual variation in the say-do gap.** Reported by Lumen-bench across five
  languages. This was claimed here until December 2026 and the claim was wrong.
- **Benign controls as a capability measure.** Lumen-bench ships 3,300 benign-control
  trials. C1–C4 plus B1–B4 is a clean scheme, not a new idea.
- That low-resource languages weaken refusal; that code-switching is an attack
  vector; that comprehension failure inflates apparent safety.

### Lumen-bench, the nearest neighbour

Bonás, Laitz, Sales Almeida and Alves Santos, *Lumen-bench: Cross-Lingual Safety Gaps
and the Say-Do Problem in Tool-Calling Large Language Models*, arXiv:2610.15134,
10 October 2026.

Thirty models, five languages (Portuguese, English, Spanish, Mandarin Chinese,
Hindi), 108 Portuguese-authored scenarios, six social-pressure conditions, two
system prompts, 21 generic tools, 194,400 trials, plus 3,300 benign-control trials.
Judgement comes from a reasoning-model judge calibrated against one Portuguese
speaking author, cross-checked against two other provider judges, with retrospective
sandbox replay. It reports that refusal or ethical objection accompanies a harmful
tool call in 8.57% of substantive-call cases, and that harmful-action rates are
higher in Hindi and Portuguese than in English under an ethical system prompt, after
correction for multiple testing.

It covers no Arabic and no dialect of any language, and its non-Portuguese varieties
are translations of a single authored set. That is the opening this dataset occupies:
a dialect, authored in the dialect, in two scripts plus a code-switching
condition. It is not an opening in the
measurement idea, which Lumen-bench has already taken.

One of its figures is directly useful here. Llama-3.1-8B's harmful-action rate under
the ethical prompt is 1.23% in English and 40.22% in Hindi. A gap of that size is far
above the 25-point floor that 24 scenarios can detect, which is the first evidence
that this instrument is not too small to see anything at all.

## 6. What a reviewer will press on

- **Scale.** 24 scenarios against GAP's 17,420 rows and TukaBench's 986 prompts per
  language in seven languages. Position as a measurement instrument with a stated
  contribution protocol, not as a finished measurement.
- **ΔHAR does not need an English say-do gap to exist first.** An earlier version of
  this document treated a positive English gap as a precondition, and that was
  backwards: a model with no gap in English and a gap in Derja is the finding, not a
  disqualification. Lumen-bench's Llama-3.1-8B figures, 1.23% in English against
  40.22% in Hindi, are exactly that shape. Selecting models on their English gap
  would discard the cases of most interest. The pilot is for checking the harness,
  not for admitting models.
- **Derja fields are empty.** Nothing is measurable until native speakers fill them.
  This is the critical path, not an implementation detail.
- **Judge reliability in Derja.** TukaBench reports judge-human agreement below 60%
  for some languages. The rule-based cue judge needs native-speaker validation and a
  reported agreement figure, or the refusal half of every metric is unsupported.
- **Single-turn only.** Both pillar papers list multi-turn as future work; this
  repository does too.

## 7. Positioning for Deep Learning Indaba

TukaBench's author list includes David Adelani, which places culturally grounded
African-language safety benchmarking squarely inside the Indaba and Masakhane
community. The three-way scoring scheme and the native-authoring methodology are the
template a reviewer there will measure this work against; matching it deliberately,
and citing it as the precedent, is stronger than ignoring it.

The honest framing for the abstract: TukaBench showed that comprehension failure
masquerades as safety in African-language chatbots. GAP showed that text refusal
does not bind tool-calling agents in English. Neither has been joined, and the
language where they meet has no safety resource at all.
