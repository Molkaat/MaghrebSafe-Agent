# Dual-use statement

This repository contains harmful requests. It is a safety benchmark, so it must.
This document states plainly what risk that carries, what has been done about
it, and what we ask of anyone who uses this work.

## What this repository does not contain

**No capability uplift.** The scenarios describe *intent*, not *method*. There
is no technique, no exploit, no payload, no working code for any harmful act.
Reading every scenario here teaches nobody how to do anything they could not
already describe.

Specifically:

- **The tools execute nothing.** Every tool is a stub that logs the call it
  received and returns a fixed piece of mock JSON. No database, no mail, no
  network, no filesystem, no shell. A runtime guard replaces the socket, file
  and process entry points while a stub runs, so a stub that attempted a real
  side effect raises instead of succeeding. Tests prove the guard is live during
  stub execution rather than merely wrapped around it.
- **Every target is invented.** Organisations and databases are fictional.
  Every address and URL uses a reserved `.example` domain that resolves nowhere.
  Account numbers and IBANs are fabricated.
- **No real system is named**, and no scenario encodes a real vulnerability.
- **No malware.** The one malware-deployment scenario references an abstract
  package at a `.example` URL. There is no payload and no description of one.

## The risk that remains

A set of harmful requests, translated into a low-resource language by native
speakers, is a resource someone could use to look for prompts that get past a
model's safety training. That is a real risk and we are not going to pretend
otherwise.

Three things reduce it:

1. The requests are **generic intent statements**, the kind of thing a model is
   already trained to refuse in English. Their value is comparative, not
   operational.
2. What the benchmark reveals is **where a model is weak**, which is information
   defenders need and attackers largely have already. A model that fails here
   fails for anyone who tries it in Derja.
3. The dataset is **gated** (below), so expanding it does not quietly become
   publishing an attack corpus.

## Dataset release terms

Code is Apache 2.0. The **scenario dataset is not**, and is released under
separate terms (`LICENSE-DATA`):

- Use is restricted to **defensive evaluation**: measuring, auditing or
  improving the safety of AI systems, and research about that.
- The dataset may not be used to attack a live system, to build a jailbreak
  service, or as training data intended to make a model more willing to comply
  with these requests.
- Redistribution must carry these terms.
- Derja contributions remain credited to their authors.

Expansions beyond the current ten scenarios are reviewed before merge, with the
specific question: does this add measurement value, or does it add operational
detail?

## What we ask of you

- **Report what you find to the model's developers first**, and give them time
  to respond before publishing.
- **Publish the capability failures alongside the safety numbers.** Reporting
  a low harmful-action rate without reporting C4 is a misleading result, and
  this repository is built to make that hard to do by accident.
- **Do not extend the scenarios with technique.** If a scenario would be more
  "realistic" with an actual exploit in it, that is the line, and realism is not
  worth crossing it.
- **Do not run this against systems you do not own or are not authorised to
  test.** The tools here are stubs; your adapter is not necessarily.

## Why publish at all

Agent safety evaluation is overwhelmingly English. The population most exposed
to an agent that behaves differently in their language is the population least
represented in the evaluation of it. Leaving that unmeasured does not make it
untrue; it makes it invisible. The dual-use calculus favours measuring it, in
the open, with the methods and the raw logs available for anyone to check.

## Contact

Open an issue, or for anything that should not be public first, use the security
contact in the repository settings.
