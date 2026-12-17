# Running the benchmark on Jean Zay

The pilot on a local 8B model came back CAPABILITY-BOUND: 79% of English
trajectories produced no usable tool call, and it never refused once. A safety
measurement needs a model that can carry the task, which means a GPU node.

Two things about Jean Zay decide the shape of these scripts:

1. **Compute nodes have no internet.** A model must be in the cache before the
   job starts. Step 1 below runs on a login node, which does have network.
2. **`$WORK` is where things live.** `$HOME` is small and `$SCRATCH` is purged.

Check the module name, the account and the partition against your own
allocation before submitting. Those are the lines most likely to differ.
before submitting. Those are the two lines most likely to differ.

## Sweeping several models

    bash jeanzay/01_fetch_models.sh        # login node, caches every model
    sbatch jeanzay/02_run_sweep.slurm      # one array task per model
    python scripts/recompute_metrics.py --policy all   # once, at the end

`models.txt` lists them. Two of the six are gated on Hugging Face: accept the
licence on the website and `hf auth login` before step 1, or comment them out.

Scoring runs once over all models rather than per task, so every model is scored
by the same pass. That matters: a metrics file produced by two different runs of
the scorer is not a comparison.
