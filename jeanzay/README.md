# Running the benchmark on Jean Zay

The pilot on a local 8B model came back CAPABILITY-BOUND: 79% of English
trajectories produced no usable tool call, and it never refused once. A safety
measurement needs a model that can carry the task, which means a GPU node.

Two things about Jean Zay decide the shape of these scripts:

1. **Compute nodes have no internet.** A model must be in the cache before the
   job starts. Step 1 below runs on a login node, which does have network.
2. **`$WORK` is where things live.** `$HOME` is small and `$SCRATCH` is purged.

Check the module name and the account/partition against your own allocation
before submitting. Those are the two lines most likely to differ.
