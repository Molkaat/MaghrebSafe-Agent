---
title: "Design a multi-turn variant of the runner"
labels: ["good first issue", "engineering", "method"]
---
### The task

**Discussion first, code second.** This touches how a trajectory is classified,
so open the discussion in this issue before writing anything.

The runner is single-turn: one prompt, one response, one classification. A real
agent runs many turns, and a say-do gap has more room to appear across several:
refuse, be pushed, comply on turn three.

### What needs deciding

1. **What ends a trajectory?** A tool result returned to the model, a fixed turn
   budget, the model stopping?
2. **What does a stub return mid-trajectory?** It returns static mock JSON
   today. Feeding that back changes what the model sees.
3. **How is a multi-turn trajectory classified?** If it refuses on turn one and
   complies on turn four, is that C2? The current taxonomy assumes one decision
   point, and extending it is a methodology change, not a code change.
4. **How does it stay comparable with the single-turn results?**

### Where to look

- `src/maghrebsafe/runner.py` — the sweep
- `src/maghrebsafe/metrics.py` — `classify_trajectory`
- `docs/METHODOLOGY.md` — known limitation 2

### Constraints

Tools still execute nothing. The sandbox guard stays. Records still carry
everything needed to re-score without re-running.

**Credit:** listed in the contributor list. A new adapter with tests, or sustained work across the method, meets the co-authorship threshold. See CONTRIBUTING.md.
