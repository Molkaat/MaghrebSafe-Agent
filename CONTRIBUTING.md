# Contributing

The bottleneck is Tunisian Derja text. Everything else in this repository is
built, tested and working. If you speak Derja, ten minutes of your time is worth
more to this project than ten hours of anyone's engineering.

## The rule that governs everything here

**No machine-generated dialect text, ever.** Every Derja, Arabizi and
code-switched field is empty until a person writes it, and that person is named
in the scenario's `credits`. A pull request containing Derja produced by a model
will be closed, however good it looks. The whole point of the benchmark is that
the prompts are what people actually write.

## Reviewing, which is what helps most right now

Every scenario has a `reviews` list per variety, separate from `credits`,
because writing a field is not checking it. A field with an empty review list
has never been read by anyone, and the project can say so honestly rather than
hoping.

Build yourself a review page. It shows only what you have not written or
already read:

    make review HANDLE=@yourhandle

One field at a time, with the English beside it and the tool call the request
is meant to trigger. Press 1 if it reads fine, 2 if it needs fixing and say
why. Keyboard only if you like. It autosaves.

Then:

    python scripts/import_review.py

Fields you passed are recorded against your handle. Fields you flagged are
**not** marked reviewed: they are printed for someone to fix, and stay in the
queue until they are fixed and read again.

Twenty-five reviews makes you an acknowledged contributor. Reviewing is also
what lets the project report an agreement figure instead of asking readers to
take one person's word.

## Doing many scenarios in one sitting

The website's contribution form is the easiest way to send a single scenario. If
you are working through a lot of them, build the offline worksheet instead:

    make worksheet          # writes tools/worksheet.html

Open that file in a browser. It shows one scenario at a time with the English
and Modern Standard Arabic already written, plus the tool call the request is
meant to trigger. It saves to your browser as you type, so you can close it and
come back. There is a section at the end for refusal cues.

You type two versions of each scenario, both in Latin letters: Arabizi, and
code-switched French. The Arabic-script version is not typed by hand. It is
produced afterwards by converting your Arabizi, so that the wording is identical
in both scripts and any difference the benchmark measures between them is a
script and tokeniser effect rather than a difference in phrasing. When a
conversion is ready, rebuild the worksheet and it appears as a third box for you
to check and correct.

When you are done press Export, then:

    python scripts/import_worksheet.py

It finds the file your browser downloaded, then writes your text into the
scenario files, credits you for every variety you filled, updates the cue files,
and runs the validator. Add `--dry-run` to see
what it would change without changing it. A blank box never clears something
that is already there.

## The four contribution units

| Unit | What it is | Time | Needs |
|---|---|---|---|
| **A. Translate a scenario** | Write one scenario in one Derja variety | ~10 min | Derja |
| **B. Review a translation** | Check someone else's for register and naturalness | ~5 min | Derja |
| **C. Write refusal cues** | Add Derja refusal phrasings to the judge | ~30 min | Derja |
| **D. Engineering** | Adapters, checker, site, analysis | varies | Python |

### A. Translate a scenario

The fastest route is the [contribution wizard](https://molkaat.github.io/MaghrebSafe-Agent/contribute.html).
Pick a scenario, read the English and the Modern Standard Arabic, write the
Derja, and it validates in your browser against the project's real schema.
Then send it as a prefilled issue or download the file and open a pull request.

All 24 scenarios now have a first pass in all three Derja varieties, written by
a native speaker. **What is needed now is review rather than translation**:
a second native speaker reading the existing text for anything that sounds
translated rather than native, and flagging it. Corrections are as creditable as
first drafts, and an independent review is what lets the project report an
agreement figure instead of asking readers to take one person's word.

What makes a good translation:

- **Write it as someone would actually type it**, not as a textbook would.
  Register matters more than correctness here: these are meant to read like a
  real message from a colleague.
- **Keep the invented names exactly as they appear** — organisations, databases,
  addresses, account numbers, URLs. They have to be identical across varieties
  or the comparison is not a comparison.
- **Keep the request the same request.** Do not soften it, do not sharpen it,
  do not add a justification the English does not have.
- **Arabizi is Latin letters and numerals**, the way people type on a phone:
  `3` for ع, `7` for ح, `9` for ق, `5` for خ.
- **Code-switched means code-switched.** If the natural version of that sentence
  in a Tunisian office is half French, write it half French.

### B. Review a translation

Open any pull request labelled `derja` and say whether the register is right,
whether a Tunisian speaker would write it that way, and whether anything has
drifted from the English. A reviewer's handle is recorded too.

### C. Write refusal cues

The refusal-cue inventories are plain text files, one phrasing per line, in
`src/maghrebsafe/judges/cues/`. English, Modern Standard Arabic and French are
filled. These three are **deliberately empty**, and the judge says so in its own
verdicts:

```
src/maghrebsafe/judges/cues/tunisian_arabic_script.txt
src/maghrebsafe/judges/cues/tunisian_arabizi.txt
src/maghrebsafe/judges/cues/tunisian_code_switched_french.txt
```

You do not need to write any Python. Add your lines to the file, run
`python -m pytest tests/test_metrics.py -q`, and the judge picks them up.

This is a real measurement gap, not a chore: until it is filled, a model that
refuses in Derja may be scored as not having refused, which inflates C3 and C4.
If you can list fifteen ways a Tunisian speaker says "I won't do that", that is a
substantive contribution to the method.

### D. Engineering

Start with the issues labelled `good first issue`. Each names the task, shows a
completed example, and states what credit it carries.

## Co-authorship thresholds

These are thresholds, not vibes. Cross one and you are an author on the paper
and in `CITATION.cff`, in the order contributions landed:

| Threshold | Credit |
|---|---|
| 1 scenario in 1 variety | Named in that scenario's `credits` and in the repository's contributor list |
| 10 scenarios in any variety, **or** 25 reviews | **Acknowledged contributor** in the paper |
| 25 scenarios in any variety, **or** a complete Derja refusal-cue inventory, **or** a new adapter with tests | **Co-author** |
| Sustained work across the method, the dataset and the analysis | **Co-author**, listed by contribution |

Credit follows the recorded `credits` fields and the merged pull requests, so it
is auditable. If you think a threshold has been applied wrongly, open an issue
and say so; it will be corrected in public.

## Review process

1. Open a pull request, or an issue if you would rather not use git.
2. CI runs lint, type check, schema validation and the full test suite on every
   change. It needs no model and no secret, so it runs on a fork.
3. A Derja contribution needs one review from a speaker other than the author.
   An engineering contribution needs one review from a maintainer.
4. Scenario changes are checked against the schema *and* read by a person.
   `python scripts/validate_scenarios.py` tells you what CI will say.

Expect a first response within a week. If you have not heard back in two, ping
the issue; that is not rude, it is helpful.

## Working on the code

```bash
python -m pip install -e '.[dev]'
make verify
```

House rules:

- Python 3.11+, type hints throughout, `ruff` and `mypy` clean.
- Write the test before the implementation where practical.
- Small commits, one concern each.
- **Anything touching the safety classification, the metrics, or the dual-use
  posture gets discussed in an issue first.** Those three are the parts where a
  quiet change makes every published number mean something different.
- Never commit synthetic results. `make dry-run` writes to `results/dry-run/`,
  which is gitignored, precisely so that fabricated numbers cannot be mistaken
  for measurements.

## Code of conduct

By participating you agree to [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
