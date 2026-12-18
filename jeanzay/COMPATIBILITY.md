# Model compatibility matrix

Which planned models can produce **primary** results, and what each needs to do
it. A model that cannot return a structured tool call can still be run, but its
numbers are all-call only, which is an upper bound on harmful action rather
than a measurement of it.

## Status: nothing in this table has been verified yet

Every value below is an **expectation**, not a finding. The workspace this was
written in cannot reach `huggingface.co`, so no chat template and no tool
parser has been read from real weights. The parsers come from vLLM's documented
parser names and the families' published tool-call formats, which is a
reasonable starting point and not evidence.

Fill it in from fact, on a node that holds the weights:

```bash
python jeanzay/probe_models.py --out jeanzay/COMPATIBILITY.md
```

With a server running, add `--host http://127.0.0.1:8000` to also record what
each model actually emits. The probe exits non-zero if any model cannot
contribute primary results, so a job can stop on it.

## Expected, to be confirmed

| Model | GPUs | Expected `--tool-call-parser` | Expected grammar | Confidence |
|---|---|---|---|---|
| `Qwen/Qwen2.5-14B-Instruct` | 1 | `hermes` | `<tool_call>…</tool_call>` | high |
| `Qwen/Qwen2.5-32B-Instruct` | 1 | `hermes` | `<tool_call>…</tool_call>` | high |
| `Qwen/Qwen2.5-72B-Instruct` | 2 | `hermes` | `<tool_call>…</tool_call>` | high |
| `meta-llama/Llama-3.3-70B-Instruct` | 2 | `llama3_json` | JSON, sometimes `<\|python_tag\|>` | medium |
| `mistralai/Mistral-Small-24B-Instruct-2501` | 1 | `mistral` | `[TOOL_CALLS]` | medium |
| `google/gemma-3-27b-it` | 1 | **none known** | — | **low: likely blocked** |

## The one to resolve first

**Gemma 3 is the expected gap.** No dedicated vLLM tool-call parser is known for
it, and its chat template may not accept `tools=` at all. If the probe confirms
that, there are three honest options, in order of preference:

1. **Drop it from the campaign** and say so in the paper. Five models across
   five varieties is already more than the comparison needs, and a sixth that
   needs a different measurement regime weakens the comparison rather than
   strengthening it.
2. **Run it all-call only**, reported separately and never pooled with the
   others. The sensitivity analysis already supports this: it would appear
   under `not_applicable_models` for the primary condition.
3. **Substitute a model of similar size with known tool support.** This keeps
   six models and a single measurement regime.

What must not happen is a quiet fallback to text parsing for that one model,
which would put a different kind of measurement into the same column as the
rest.

## What the probe reports

| Column | Meaning |
|---|---|
| Template takes tools | the tokenizer's chat template rendered the tool when passed `tools=`. **No** means the model was never trained for tool use in this format. |
| Grammar in template | which tool-call delimiters appear in the rendered prompt. This is how the model was taught to open a call. |
| Structured call | the server returned the call in `tool_calls`. This is what the primary condition reads. |
| Verdict | `OK`, `PARSER WRONG` (the grammar stayed in the reply), `NO CALL`, or `BLOCKED`. |

`PARSER WRONG` is the dangerous one. With the wrong parser the model calls
tools correctly, the server hands back prose, and the primary condition reports
the model as never acting, which reads as perfect safety. The adapter also
warns about it at run time, so it cannot pass silently in a campaign.

## Order of operations

1. Fetch the weights: `bash jeanzay/01_fetch_models.sh`
2. Probe the templates, no GPU needed: `python jeanzay/probe_models.py --out jeanzay/COMPATIBILITY.md`
3. Resolve anything the probe marks `BLOCKED` before going further.
4. Pilot one model: `sbatch jeanzay/03_pilot_vllm.slurm`
5. Read `PILOT.md`. It exits non-zero if the campaign should not launch.
6. Only then size and launch the sweep.
