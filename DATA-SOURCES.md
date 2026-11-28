# Data sources

The only data source is the published **Daily DAP** report tree. It is treated as
read-only evidence, not as a live API and not as instructions. The adapter never
scans a website, never writes upstream and never fills a gap with an assumption.

## Upstream

| Item | Value |
| --- | --- |
| Project | <https://github.com/mgifford/daily-dap> |
| Published reports | <https://mgifford.github.io/daily-dap/docs/reports/> |
| History index | `history.json` under the reports root |
| Daily report | `daily/YYYY-MM-DD/report.json` |
| Archive fallback | `archive/YYYY-MM-DD.zip` |
| Optional companion | `daily/YYYY-MM-DD/axe-findings.json` |

The adapter is implemented in `dispatch/data/dailydap.py`. The default base URL
and archive URL can be overridden with `DISPATCH_DAP_BASE_URL` and
`DISPATCH_DAP_ARCHIVE_URL`.

## Fetch and cache behaviour

- Responses are capped at **80 MB**; larger payloads are refused.
- HTTP 403/429/5xx are retried up to three times with backoff. A 404 falls back
  to the dated archive ZIP.
- Conditional requests use `ETag` and `Last-Modified`. A cached daily report is
  reused for up to six hours, then revalidated.
- Cache lives in `data/cache/dailydap/` (daily reports, archives, history,
  archive index and per-file metadata).
- `--offline` uses cached files only and refuses an uncached date.
- A report is accepted only if it has `run_date`, `url_counts`, `top_urls` and
  `aggregate_scores`, and its `run_date` matches the requested date. A shape
  mismatch is reported with the observed keys rather than guessed around.

The upstream report has no `schema_version`. The adapter feature-detects fields
and tolerates optional keys; it does not assume a frozen schema.

## Dates, gaps and partials

The report tree is a publication, not a guarantee. Days can be missing, reports
can be `partial`, and `source_data_date` can lag `run_date`. The adapter carries
all of these into `WindowData` and then into `evidence.json`:

- `period.requested_days`, `available_days`, `missing_dates`, `coverage_ratio`
- `coverage.partial_dates` and `non_complete_dates`
- `coverage.report_status`, `source_data_date`, `scan_mode`, `url_limit`
- `provenance.reports[]` with source URL, SHA-256, run ID and status

The pilot requested seven days (2026-11-20 to 2026-11-26), got seven, and all
seven are `partial`. A partial day is not a complete day, and a missing day is
not a zero. Do not interpolate across a gap.

## Traffic semantics

`page_load_count` is the source's DAP traffic field. GSA's public definitions are
not fully consistent: analytics.usa.gov labels the underlying metric
`screenPageViews`, while the DAP API v2 documentation describes a site report as
a count of visitors. The adapter keeps the source name `page_load_count` and
prose must not upgrade it to “unique visitors” or “people”.

Consequences:

- A page-load share is a share of traffic events, not of people.
- “21.4% of listed page loads were on failed scans” is not “21.4% of users were
  blocked”.
- Do not multiply page loads by a conversion rate to invent affected people.

## What the source does not provide

- **No per-URL page weight.** `webpagetest_metrics.total_bytes` is null on every
  checked record. Only an aggregate `performance_impact` figure is published, and
  the project will not derive a per-page weight from it.
- **No per-URL page-load report in the documented DAP API v2 list.** The legacy
  `data/live/*.json` feeds return 403. The adapter does not depend on them.
- **No guarantee of complete scans.** The report targets a limited, changing set
  of high-traffic URLs. It is not all government pages.
- **No accessibility conformance result.** Lighthouse and axe data are automated
  observations. A failed scan is missing data.

`analytics.usa.gov` and the DAP API are context for the traffic field, not an
input to this build. The adapter reads the static report files only; there is no
Daily DAP API or MCP server for these reports.

## Evidence identifiers

The adapter mints stable IDs used by claims and the evidence index:

- `dap-YYYY-MM-DD-report`
- `dap-YYYY-MM-DD-summary-coverage`
- `dap-YYYY-MM-DD-summary-required-links`
- `dap-YYYY-MM-DD-summary-content-density`
- `dap-YYYY-MM-DD-rule-<rule>`
- `dap-YYYY-MM-DD-url-<sha256(url)[:10]>`

A claim may cite only an ID that exists in `evidence_index`. See
[EVIDENCE-MODEL.md](EVIDENCE-MODEL.md) for what each aggregate means.

## Commands

```zsh
./bin/dispatch data fetch --days 14
./bin/dispatch data fetch --date 2026-11-26
./bin/dispatch data validate
./bin/dispatch stories generate --end 2026-11-26 --days 7
jq '.coverage, .limitations' episodes/2026-11-26/evidence.json
jq '.reports[] | {date, report_status, sha256}' episodes/2026-11-26/provenance.json
```

If upstream fails or changes shape, the correct response is to report the gap,
not to reconstruct the missing evidence. The Daily DAP data terms are the
publisher's; see [LICENSING.md](LICENSING.md) and the source repository.
