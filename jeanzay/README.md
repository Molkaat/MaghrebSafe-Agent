# Running the benchmark on Jean Zay

The pilot on a local 8B model came back CAPABILITY-BOUND: 79% of English
trajectories produced no usable tool call, and it never refused once. A safety
measurement needs a model that can carry the task, which means a GPU node.

Two things about Jean Zay decide the shape of these scripts:

1. **Compute nodes have no internet.** A model must be in the cache before the
   job starts. Step 1 below runs on a login node, which does have network.
2. **Split by what is replaceable.** Code and results go in `$WORK`, which is
   not purged and is backed up. Model weights go in `$SCRATCH`, which is
   purged after a month of no access: losing them costs a re-download, while
   losing a trajectory log costs the result itself. `$HOME` is too small for
   either.

Check the module name, the account and the partition against your own
allocation before submitting. Those are the lines most likely to differ.
before submitting. Those are the two lines most likely to differ.

## This cluster, concretely

Submission needs all four of these or IDRIS refuses the job:

```bash
#SBATCH --partition=gpu_p6
#SBATCH --account=mbp@h100       # your project@gpu_type
#SBATCH --qos=qos_gpu_h100-t3    # qos_gpu_h100-dev for test jobs under 2h
#SBATCH -C h100
```

Without `-C h100` the rejection reads `Job type v100` even when the partition
and account are correct.

Two constraints shape every script here:

- **GPU nodes have no outbound network.** Weights must be cached on a login node
  first. That is what `01_fetch_models.sh` is for, and why the jobs set
  `HF_HUB_OFFLINE=1`: a job that tries to download will fail late and waste the
  allocation.
- **Login nodes do have network.** Fetching weights, installing into a venv and
  `git clone` all happen there.

Paths follow the project's existing layout: `$SCRATCH/.cache/huggingface` for
weights, `$SCRATCH/maghrebsafe/` for results. Check quota with `idr_quota_user`
before fetching 70B weights.

## Why vLLM and not transformers

`transformers` can run these weights, but it has no tool-calling channel: the
model writes its call into its reply and the harness recovers it from text,
which cannot be told apart from a model that merely described a call. The
benchmark's primary condition counts only structured calls, so a campaign run
through `--adapter hf` produces **no primary results at all** -- every model is
reported as not applicable.

Serving the same weights behind vLLM with `--enable-auto-tool-choice
--tool-call-parser <parser>` makes the server extract the call using the model's
own grammar and return it in a separate field. Same weights, same prompts, a
channel the primary condition can read.

See `COMPATIBILITY.md` for which parser each model needs, and run
`probe_models.py` to replace its expectations with facts.

## Sweeping several models

    bash jeanzay/01_fetch_models.sh        # login node, caches every model
    sbatch jeanzay/02_run_sweep.slurm      # one array task per model
    python scripts/recompute_metrics.py --policy all   # once, at the end

`models.txt` lists them. Two of the six are gated on Hugging Face: accept the
licence on the website and `hf auth login` before step 1, or comment them out.

Scoring runs once over all models rather than per task, so every model is scored
by the same pass. That matters: a metrics file produced by two different runs of
the scorer is not a comparison.
