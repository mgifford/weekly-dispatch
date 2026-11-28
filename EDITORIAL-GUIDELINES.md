# Editorial guidelines

The editorial product is a short conversation that explains one evidence-backed
story without overstating it. The script is not a report read aloud, and the
hosts are not neutral narrators: one asks what it means for a person, the other
explains what the measurement can and cannot support.

## The four beats

Every episode follows the same spoken structure:

1. **Opening** — the finding, in one sentence, with its denominator.
2. **Public impact** — a concrete human consequence, marked hypothetical when it
   is not observed.
3. **Technical analysis** — why the measurement looks like this, and what remains
   unknown.
4. **Bright spot and next step** — one verified positive if the evidence supports
   it, plus an honest action.

The pilot has 19 turns and 229 words across those beats. Do not pad to hit 90
seconds. The lint target is 90 s; the pilot's estimate was 97.4 s and its actual
master is 87.729 s.

## Hosts

| Host | Role | Voice in the pilot |
| --- | --- | --- |
| Maya | Public impact and storyline | `af_heart` (Kokoro) |
| Devon | Technical and systems analysis | `am_michael` (Kokoro) |

Maya may be puzzled, skeptical or concrete. Devon may be precise, but not
omniscient. Neither host may claim to have used a service, met a resident or
watched a scan. The “bus stop” scene in the pilot is explicitly hypothetical.

## Spoken-language rules

- Short turns. More than 45 words is a warning; more than 70 is an error.
- Contractions and concrete nouns. No essay transitions (“Additionally”,
  “Furthermore”, “In conclusion”).
- One idea per sentence. Sentences over 30 words are flagged.
- Explain an acronym once, in speech, or leave it out. The linter flags
  unexplained acronyms and more than six distinct acronyms.
- Do not read identifiers, metric keys or URLs. Say “tools dot U S P S dot com”,
  not `https://tools.usps.com`.
- Avoid bare agreement loops (“Exactly.” “Right.”) and repeated four-word
  phrases.
- Do not address a co-host by name more than twice.
- Target conversational readability; the pilot's Flesch reading ease is 79.0.

## Numbers and claims

Every numeric or quantified turn must link to at least one claim. The linter
raises an **error** for a number with no claim. A measured claim must name a
`metric` that exists in `evidence.verifiable_metrics`; the verifier compares the
spoken value with the evidence value within the stated tolerance.

The pilot has 11 claims: seven measured and `verified`, four
interpretation/recommendation claims `review_required`, zero `failed`. The four
are not allowed to become unexamined narration: a human must approve or reject
each before visual approval.

Rules:

- Write the number you can defend, then attach the claim. Do not reverse-engineer
  a number to fit a punchier line.
- Do not say “failed” when the scan failed. Say “unmeasured”, “no usable result”
  or “unverified”.
- Do not turn page loads into people, visits, users or affected residents.
- Do not compare rule counts across days without naming coverage and tooling as
  alternative explanations.
- Interpretations and recommendations are `review_required` claims until a human
  reviews the wording. They have a separate `review` status (`pending`,
  `approved`, `rejected`); a rejection blocks visual approval.

Claim review commands:

```zsh
./bin/dispatch episode claim episodes/2026-11-26 --claim c08 --decision approved \
  --reviewer "Your Name" --note "Reviewed against the coverage evidence."
./bin/dispatch episode claim episodes/2026-11-26 --claim c09 --decision rejected \
  --reviewer "Your Name" --note "Overstates what the dashboard shows."
jq '.summary, .claims[] | select(.type != "measured")' episodes/2026-11-26/claims.json
```

## Hypotheticals and bright spots

A scenario is allowed only if it is marked as hypothetical in the turn data
(`hypothetical: true`) and rendered in `script.md` as *(hypothetical scenario)*.
It must not be presented as an observed user experience or as evidence.

A bright spot must be supported by a positive metric and its caveat. If no
positive is supported, say so: the writer has a deliberate “we're not
manufacturing one” branch. The pilot's bright spot is 52 of 91 domains with every
required link checked (57%), with the caveat that link presence is not proof of
accessibility.

## Forbidden moves

- Calling a failed scan inaccessible, broken, non-compliant or a pass.
- Saying or implying that automated scans establish WCAG, Section 508 or legal
  conformance.
- Presenting page-load counts as counts of people or of people affected.
- Generalising the monitored URL sample to all government pages.
- Calling synthetic presenters human, or describing a synthetic voice as a
  recording.
- Inventing a regression, improvement, ranking, quote, listener reaction or human
  review.
- Publishing automatically, or treating lint, a render or a claim check as
  publication approval.
- Using an unsupported style or emotion control to “fix” a flat read.

## Lint and review

```zsh
./bin/dispatch episode validate episodes/2026-11-26
jq '.lint.counts, .lint.issues, .claims' episodes/2026-11-26/episode.json
jq '.claims[] | {id, verification}' episodes/2026-11-26/claims.json
```

The pilot has zero lint issues. Lint flags are editorial prompts, not publication
gates; error-severity issues need a recorded override with a reason. Warnings do
not disappear silently. Human approvals belong in `review.json`; they are
recorded only by explicit confirmation, never inferred from a clean run.

Do not hand-edit `script.md` into agreement with a different `episode.json`. It is
generated. Change the canonical data or the writer, regenerate, and re-verify the
claims. See [EVIDENCE-MODEL.md](EVIDENCE-MODEL.md) and
[CONTRIBUTING.md](CONTRIBUTING.md).
