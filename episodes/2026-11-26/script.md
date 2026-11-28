# The Weekly Dispatch — 2026-11-26

**Episode:** `weekly-dispatch-2026-11-26`  
**Reporting window:** 2026-11-20 → 2026-11-26 (7 of 7 days available)  
**Theme:** coverage_gap  
**Evidence confidence:** high

> The presenters are animated characters. Their voices are synthetic unless stated otherwise. This episode is generated from published monitoring data; it does not establish WCAG or Section 508 conformance.

## Script


### Opening

**Devon:** 8 of the 99 most-visited government pages produced no usable scan results this week.[^c01][^c02]

**Maya:** Blank, as in broken?

**Devon:** Blank as in unmeasured. The scanner didn't get a result, so we don't get to call it a pass or a fail.[^c08]

**Maya:** Fair. Which page?

**Devon:** tools dot U S P S dot com. About 11 million page loads, and it failed all 7 days.[^c03][^c04]


### Public impact

**Maya:** Imagine you're at a bus stop, trying to find out when your benefits arrive, and the signal is barely there. *(hypothetical scenario)*

**Devon:** And the public report has nothing for that page. Not a pass, not a fail. A blank.

**Maya:** That's what bothers me. Silence looks a lot like good news if you're not reading closely.[^c09]

**Devon:** About 21.4 percent of the page loads listed in the report were on pages that failed to scan.[^c05]


### Technical analysis

**Maya:** Why would a scan fail?

**Devon:** Blocking, a rendering timeout, or a scanner problem. The same empty result day after day usually points at blocking or the scanner itself.

**Maya:** And from outside, you can't tell which.

**Devon:** Not from this evidence. So the honest label is unverified, not failing.[^c10]

**Maya:** So what now?

**Devon:** Check it by hand. Fix the scanner before blaming the page.[^c11]


### Bright spot and next step

**Maya:** Give me something that works.

**Devon:** 52 of 91 domains had every required link we checked. Privacy, contact, and freedom of information.[^c06][^c07]

**Maya:** The basics are achievable.

**Devon:** Full evidence is linked, including every page we couldn't measure.

## Claims and evidence

[^c01]: **8 of 99 pages failed to scan** — verified. Evidence: `dap-2026-11-26-summary-coverage`. Claim value 8 vs evidence 8 (tolerance 0%).
[^c02]: **99 pages were listed** — verified. Evidence: `dap-2026-11-26-summary-coverage`. Claim value 99 vs evidence 99 (tolerance 0%).
[^c03]: **https://tools.usps.com had about 11 million page loads** — verified. Evidence: `dap-2026-11-26-url-21e69926b3`, `dap-2026-11-26-summary-coverage`. Claim value 11096890 vs evidence 11096890 (tolerance 5%).
[^c04]: **https://tools.usps.com failed on 7 of 7 days** — verified. Evidence: `dap-2026-11-26-url-21e69926b3`, `dap-2026-11-26-summary-coverage`. Claim value 7 vs evidence 7 (tolerance 0%).
[^c05]: **21.4 percent of listed page loads were on pages that failed to scan** — verified. Evidence: `dap-2026-11-26-summary-coverage`. Claim value 21.4 vs evidence 21.4 (tolerance 2%).
[^c06]: **52 of 91 domains passed required-link checks** — verified. Evidence: `dap-2026-11-26-summary-required-links`. Claim value 52 vs evidence 52 (tolerance 0%).
[^c07]: **91 domains were checked for required links** — verified. Evidence: `dap-2026-11-26-summary-required-links`. Claim value 91 vs evidence 91 (tolerance 0%).
[^c08]: **A failed scan means the page was not measured; it is not evidence that the page failed.** — review_required. Evidence: `dap-2026-11-26-url-21e69926b3`, `dap-2026-11-26-summary-coverage`. Interpretation: a human must review the wording.
[^c09]: **A missing result can be misread as a positive result by people reading a public dashboard.** — review_required. Evidence: `dap-2026-11-26-summary-coverage`. Interpretation: a human must review the wording.
[^c10]: **The available evidence cannot distinguish blocking, a rendering timeout, or a scanner fault.** — review_required. Evidence: `dap-2026-11-26-summary-coverage`, `dap-2026-11-26-url-21e69926b3`. Interpretation: a human must review the wording.
[^c11]: **A manual check is a proportionate next step before blaming the page or changing the scanner.** — review_required. Evidence: `dap-2026-11-26-summary-coverage`, `dap-2026-11-26-url-21e69926b3`. Interpretation: a human must review the wording.

## Limitations

- A failed scan does not establish that the page is inaccessible.
- Page-load volume is not the number of people affected.
- The monitored URL set is a limited, changing sample.
- 7 of 7 available days are marked partial by the source.
- Automated scans cannot establish WCAG, Section 508, or any legal conformance.
- A failed scan is missing data, not a failure of the page or a pass.
- Page-load counts are not counts of people and do not measure who was blocked.
- Rule-count changes may reflect scan coverage, extractor versions or page changes.
- The monitored URL set is a limited, high-traffic sample, not all government pages.
- Words per megabyte is an experimental indicator and can mislead on interactive pages.
- Per-URL page weight is not published; only an aggregate performance-impact figure is available.

## Review

Status: **preview_ready**. See `review.json`, `claims.json` and `evidence.json`. Lint flags are editorial prompts, not publication approval.
