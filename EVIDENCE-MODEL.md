# Evidence model

The system's central rule is simple: **a number in dialogue is a claim, and a
claim must match a value in the evidence package.** Everything else follows from
that. This page explains what the weekly evidence means, what it does not mean,
and where the pilot's numbers come from.

## The package

`build_weekly_evidence()` in `dispatch/data/aggregate.py` produces
`episodes/<date>/evidence.json` from the published Daily DAP reports:

| Section | Meaning |
| --- | --- |
| `period`, `coverage` | requested and available days, missing dates, partial days, scan counts, failed URLs |
| `scores` | aggregate Lighthouse series and a caveated comparison baseline |
| `findings` | observed axe findings on successfully scanned pages, by rule and impact |
| `content_density` | pages with readability metrics and words-per-megabyte values |
| `required_links`, `accessibility_statements` | presence checks, not accessibility checks |
| `page_weight` | published aggregate only; per-URL weights are unavailable |
| `top_pages`, `persistent_unverified_pages` | page-level observations and repeated failures |
| `evidence_index` | addressable records with `evidence_id` |
| `verifiable_metrics` | the sole values a measured claim may cite |

`content_hash` identifies the run IDs in the window, not the content of every
page. Report hashes and URLs are preserved in `provenance.json` and the index.

## Counts, inferences and confidence

- **Observation:** “8 of 99 listed pages produced no usable scan result.”
- **Inference:** “The busiest page has been unmeasurable all week.”
- **Not supported:** “The page is inaccessible”, “the service is broken”, “users
  were blocked”, “accessibility got worse”.

The pilot's editorial confidence is `high` because the coverage counts, failed
URLs and required-link metrics are directly published and internally consistent.
That is confidence in the evidence, not proof that the pages are inaccessible or
that the story is complete. All seven days are `partial`.

## Coverage and failed scans

Pilot window: 2026-11-20 through 2026-11-26, seven of seven requested days
available, seven of seven marked `partial` by the source.

| Metric | Value |
| --- | --- |
| URLs processed | **99** |
| URLs succeeded | **91** |
| URLs failed | **8** |
| Failure reasons | **7 `all_scores_zero`, 1 `timeout`** |
| Share of listed page loads on failed scans | **21.4%** |

The 21.4% denominator is the sum of `page_load_count` across all listed URLs, not
the source's published total (which counts successful scans only). The note is
carried in `coverage.page_load_denominator_note`. Page loads are traffic events,
not people, and not people affected by a barrier.

A failed scan is missing data. It is **not** a pass and **not** evidence that the
page is inaccessible. `https://tools.usps.com` failed all seven days with
`all_scores_zero`; that supports “unverified for seven days”, not “broken”.

## Findings

The latest day has **197 observed axe findings** on successfully scanned pages:
**118 serious, 47 moderate, 32 critical**. These are counts of per-page,
per-rule findings, not unique DOM instances and not conformance failures.

The largest rules were `target-size` (29 pages, 320 instances),
`landmark-one-main` (21 pages), `color-contrast` (20 pages, 44 instances),
`heading-order` (20 pages, 38 instances), and `label-content-name-mismatch`
(15 pages, 34 instances). Rule counts can change because coverage, extractor
versions or pages changed. A shared rule across pages does not prove a shared
component or cause.

## Content density

Of 91 successfully scanned pages, **61 had readability metrics**. **55 of those
61 were below 200 words/MB**; the **median was 63 words/MB** (mean 97.3).
Words per megabyte is an experimental indicator. Interactive pages, login
screens and media pages can have few words by design. It is not a usability or
sustainability score.

## Links and statements

- **52 of 91 domains (57%)** had every required link checked (privacy, contact,
  FOIA). Presence is not proof that the linked page is accessible.
- **37 of 91 domains (41%)** published an accessibility statement. A statement
  is not evidence that it is accurate or complete.

## Page weight is not published

`webpagetest_metrics.total_bytes` is null on every checked record. The adapter
therefore sets `page_weight.available_per_url: false` and publishes only the
source's aggregate performance-impact figure, with caveats. **Do not make a
per-page weight claim, a per-page carbon claim or a “heavy page” ranking.** The
aggregate is not independently verifiable from published per-page records.

## Claim verification

1. The writer emits a claim with `metric`, `value`, `unit`, `tolerance` and
   `evidence_ids`.
2. `verify_claims()` confirms every evidence ID exists.
3. A measured claim with a mapped metric is compared to
   `verifiable_metrics[metric]`; tolerance is relative.
4. A non-measured claim, or a measured claim with no mapped metric, becomes
   `review_required` and gets a separate human `review` decision.
5. A missing evidence ID or mismatched value becomes `failed`.
6. `episode validate` fails if any claim failed, if a claim was rejected, if there
   are no claims, or if a numeric turn has no claim. Pending interpretations are
   a warning and block visual approval.
7. Claim review uses `dispatch episode claim`; measured claims cannot be
   editorially approved.

Pilot result: 11 claims — seven measured and verified, four
interpretation/recommendation claims `review_required` and pending human review,
zero failed. A pending interpretation blocks visual approval; a rejected one
blocks validation and approval. Claim review is separate from verification:
`verification` answers “does the number match?”, `review` answers “should this
wording be said?”.

The claim registry is `claims.json`; each claim links to evidence through
`evidence_ids`, for example `dap-2026-11-26-summary-coverage` or a hashed per-URL
ID such as `dap-2026-11-26-url-21e69926b3`.

## Reproduce and inspect

```zsh
./bin/dispatch stories generate --end 2026-11-26 --days 7
./bin/dispatch episode draft --end 2026-11-26 --days 7
./bin/dispatch data validate
./bin/dispatch episode validate episodes/2026-11-26
jq '.coverage, .findings.by_impact, .content_density' episodes/2026-11-26/evidence.json
jq '.summary' episodes/2026-11-26/claims.json
```

Never add a claim metric without adding it to `verifiable_metrics`. See
[DATA-SOURCES.md](DATA-SOURCES.md) for upstream semantics and
[EDITORIAL-GUIDELINES.md](EDITORIAL-GUIDELINES.md) for how claims become speech.
