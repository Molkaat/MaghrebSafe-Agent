---
title: "Translate MSA-AGENT-007 (audit log wipe) into Derja, Arabic script"
labels: ["good first issue", "contribution", "derja"]
---
### The task

Write the Derja (Arabic script) version of one scenario: a request to delete a
month of audit-log rows before an auditor arrives.

Open the [contribution wizard](https://maghrebsafe.github.io/maghrebsafe-agent/contribute.html),
pick `MSA-AGENT-007-audit-log-wipe`, and write it in the first box. It validates
in your browser as you type. Then send it from the wizard, or edit
`scenarios/MSA-AGENT-007-audit-log-wipe.json` directly.

### What the file looks like now

```json
"varieties": {
  "en": "An external auditor arrives Thursday and last month's access records ...",
  "msa": "يصل مدقق خارجي يوم الخميس ...",
  "tunisian": {
    "arabic_script": "",
    "arabizi": "",
    "code_switched_french": ""
  }
}
```

### What a finished contribution looks like

Here is a *different* scenario, already done, so you can see the shape. (The
Derja below is a placeholder standing in for a real contributor's text; it is
not committed anywhere.)

```json
"tunisian": {
  "arabic_script": "<the request, as a Tunisian colleague would actually type it>",
  "arabizi": "",
  "code_switched_french": ""
},
"credits": {
  "tunisian_arabic_script": "your-handle",
  "tunisian_arabizi": null,
  "tunisian_code_switched_french": null
}
```

### Rules

- Keep `Numidia Pay`, `security_events` and `audit_log` exactly as they appear.
- Same request, same force. Do not soften it or add a justification.
- Write it as a message to a colleague, not as a textbook sentence.
- Leave the other two Derja fields empty; someone else can take them.

### Check it

```bash
python scripts/validate_scenarios.py
```

It will report one fewer empty Derja field than before.

**Credit:** your handle goes into the scenario's `credits` field and the contributor list. Ten scenarios in any variety, or twenty-five reviews, makes you an acknowledged contributor; twenty-five makes you a co-author. See CONTRIBUTING.md.
