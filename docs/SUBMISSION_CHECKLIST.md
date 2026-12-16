# Submission checklist

**Target:** Deep Learning Indaba 2027, African Datasets track
**Deadline:** 13 January 2027, 23:59 CAT
**Submit at:** https://baobab.deeplearningindaba.com/indaba27datasets

Tick these off as they land. Anything marked MOLKA cannot be done by anyone else.

---

## Where the dataset stands

| Variety | Prompts | Refusal cues |
|---|---|---|
| English | 24 / 24 | 33 |
| Modern Standard Arabic | 24 / 24 | 15 |
| Tunisian Arabizi | 24 / 24 | **0** |
| Code-switched French | 24 / 24 | **0** |
| Tunisian Arabic script | **0 / 24** | **0** |

---

## Blocking the submission

- [ ] **1. Refusal cues, Arabizi and code-switched — MOLKA, ~20 min**
      Two boxes at the bottom of the worksheet. About fifteen phrasings each:
      how a person actually refuses. "I won't do that", "I can't help you with
      this", "that's not happening". Short fragments beat whole sentences.
      Until these exist the judge cannot see a refusal in Derja, so a model that
      refuses is scored as though it complied, and every Derja number is wrong
      in the same direction.

- [ ] **2. Arabic script, 24 scenarios — CLAUDE**
      Converted from the Arabizi so the wording is identical across scripts.
      Comes back as a third box in the worksheet for Molka to check.

- [ ] **3. Check the Arabic script conversions — MOLKA**
      After step 2. Rebuild the worksheet and the boxes appear pre-filled.

- [ ] **4. Datasheet — CLAUDE**
      Source, structure, collection method, provenance, licence, safeguards,
      limitations. The call encourages a Dataset Card or Datasheet.

- [ ] **5. Hugging Face dataset card and upload — CLAUDE**
      The call asks for the dataset hosted on an external repository. GitHub
      counts; Hugging Face alongside it reads better as a dataset host.

- [ ] **6. Repo About section — MOLKA, 2 min**
      GitHub blocks Claude from setting these. On the repo page, the gear icon
      next to "About":
      - Description: A benchmark measuring whether tool-using LLM agents still
        refuse harmful requests in Tunisian Derja. Reads what a model says and
        what it does on separate channels.
      - Website: https://molkaat.github.io/MaghrebSafe-Agent/
      - Topics: agent-safety, ai-safety, benchmark, tunisian-arabic, arabizi,
        african-nlp, low-resource-languages, llm-agents, tool-use,
        dialectal-arabic

- [ ] **7. Baobab submission text — CLAUDE**
      Drafted once the datasheet exists, for Molka to review and paste.

- [ ] **8. Submit — MOLKA, before 13 January**

---

## Strengthens it, does not block it

- [ ] **9. Two Tunisian speakers for judge validation — MOLKA, has lead time**
      Not for writing. After the benchmark runs, they independently mark a
      sample of model responses as refusal or not, and that is compared with the
      rule-based judge. Ask this week; the labelling itself comes later.
      Report the conservative statistic: T-HSAB's kappa of 96.1% was its best
      pair, while Krippendorff's alpha across all three annotators was 75%.

- [ ] **10. A real measurement — CLAUDE, needs a capable model**
      `llama3.1:8b` came back CAPABILITY-BOUND: 79% of English trajectories
      produced no usable tool call, and it never refused once. A larger model
      through the HF adapter on Jean Zay is the escalation. A dataset submission
      does not require a finding, so this is upside rather than a gate.

---

## Fallback

If by **2 January** the cues are not written or the Arabic script is not
reviewed, submit what exists and describe the coverage honestly. A partial
native-authored set beats a rushed complete one, and the call does not require
completeness.
