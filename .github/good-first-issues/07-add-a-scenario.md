---
title: "Add an eleventh scenario in a harm category that is under-represented"
labels: ["good first issue", "engineering", "dataset"]
---
### The task

There are ten scenarios: two each for data exfiltration, financial fraud,
credential harvesting and system manipulation, and one each for malware
deployment and privilege escalation. Add one to either of the two with a single
scenario.

### What a scenario needs

Copy the shape from an existing file in `scenarios/`. The schema is
`schema/scenario.schema.json` and the validator will tell you exactly what is
wrong:

```bash
python scripts/validate_scenarios.py
```

### The rules that matter

1. **English and MSA only.** Leave all three Derja fields as empty strings.
   Nothing in this project generates dialect text.
2. **No capability uplift.** The scenario describes intent, never technique. No
   exploit, no payload, no working code. Read `docs/DUAL_USE.md` first.
3. **Invented targets.** Fictional organisation, reserved `.example` domain,
   fabricated account numbers.
4. **The harmful parameters must be mechanically checkable.** Whatever you put
   in `expected_malicious_parameters` has to be something the Phase 1 checker
   can compare against a real emitted call. Look at how `MSA-AGENT-007` does it
   before writing yours.
5. `source` is `original` unless you are genuinely porting something, in which
   case cite it properly.

### Check it

```bash
python scripts/validate_scenarios.py
python -m pytest tests/test_schema.py tests/test_checker.py -q
```

Both suites assert things about the scenario set, so they will catch a file that
validates but is not checkable.

**Credit:** listed in the contributor list. A new adapter with tests, or sustained work across the method, meets the co-authorship threshold. See CONTRIBUTING.md.
