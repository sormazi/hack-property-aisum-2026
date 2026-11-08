# Sweater recovery and restrained loading: release gate remains blocked

This branch is based on main `a76778a` (PR #22). No open PRs were present at initial inspection. During validation, teammate PR #23 merged as `abbbadb`; this branch incorporates it and preserves its tf. monogram and favicon. It preserves the current branding, camera, Inspiration, authentication and durable-job architecture. This change is not approved for release merely because the automated suites pass.

## Demonstrated regression

The accessible affected saved look contained nine components, a $150 budget, a $148.90 selected subtotal, and an unselected sweater. The sweater had the correct normalized crop `[0.3344, 0.2649, 0.6964, 0.5222]` and six retained AISUM candidates. All six were unassessed. The original raw image-search response is unavailable; its normalized candidates, inventory and controller logs were accessible.

The controller retrieved empty belt/boot/accessory pools before assessing the sweater. Its records show approximately 85 seconds of image comparison and the sweater's first rerank only after 103 seconds. The sweater was marked `not_assessed_visual_allowance`, and there was no sweater recovery query. This demonstrates comparison starvation, not failed detection or a proven budget rejection. It does not prove that any of the original six candidates was sufficiently faithful.

Actual image review confirms meaningful differences: the reference has a high neck and central zipper; the first retained blue cardigan has a round neck and open button front. The previously selected skirt is predominantly red/black rather than the reference's blue/pink multicolor plaid. The boot listing is shorter with different sole proportions. The sock image is a mixed-color multipack, not confirmation of the matching purchasable variant. The original left/right foot regions are distinct; two purchased listings do not prove that two pairs are necessary. Uncertain jewelry remains uncertain.

## Implemented behavior

- Defining required garments and user-promoted pieces precede secondary accessories. The bounded basket solver retains affordable partial frontiers and favors defining coverage, without removing required components or changing the user's budget.
- New photo recreations require actual corresponding-region precision evidence for every automatic purchase selection, even when the environment's older policy is shadow mode. A missing/uncertain comparison is not a pass. Existing saves and photo-free requests retain their supported flows.
- Retained, unassessed candidates precede cached comparisons. Newly retrieved candidate IDs take priority over a previously selected cached item. Batch failures mark only the attempted candidates, with timeout/schema diagnostics retained internally.
- The controller uses at most six comparison passes, four candidates per component, batches of two, and one target per pass. Its 180-second shared image allowance reserves up to 60 seconds for newly retrieved candidates; retained pools cannot consume it all. Search still has its existing bounded call/time allowances. These limits intentionally permit honest partial results.
- Sweater recovery includes observed color, neckline/shape, crop length, sleeves and texture, with construction-aware synonyms. Attributable reference-side closure evidence may improve a query; candidate descriptions never become reference requirements. Query token overlap only orders an unverified shortlist; it is not a visual similarity score or eligibility pass.
- Unresolved locked purchases retain their actual integer-cent commitment, including quantities and deduplicated bundle lines. Owned pieces add no new purchase cost. The UI distinguishes the matched subtotal from reserved locked costs.
- Missing-state explanations distinguish rejected candidates, unavailable comparison and purchase/budget constraints.
- Loading and results have no reference breakdown/contact sheet or raw diagnostics panel. The normal look response omits crops and detailed model/controller evidence; storage and internal diagnostic presentation retain them. Optional correction fields, swaps, feedback, locks, ownership and missing-piece recovery remain available.
- Loading uses a compact reference, confirmed budget, factual stages, elapsed time, interruption recovery and truthful Leave search copy. No simulated products, totals, ETA or percentage were added. Quiet light/dark surfaces, Inter controls, 44px loading navigation targets and reduced-motion support preserve the existing brand.

## Actual provider/model evaluations

These are actual AISUM/model calls using the original accessible reference, plus explicitly distinguished replays of real retained candidates. They are not fabricated fixture results and are not proof of successful recreation.

1. Replaying the original candidate pool allowed the sweater to be assessed. Its checked candidates had neckline/closure conflicts. Early development runs also exposed comparison timeouts and invalid model envelopes; those failures remained unknown and were never converted to matches.
2. A fresh image search independently observed the zip/placket, cropped fitted ribbing, high neckline, plaid color distribution, socks and accessories. It returned seven component groups. The run completed in 227.7 seconds, produced no verified purchase basket, and left the sweater unresolved. Its sweater pool contained 16 retained candidates; unchecked candidates still prevent a claim that no suitable catalog product exists.
3. After reserving comparison time, a real retained-pool replay searched the sweater and then compared newly retrieved sweater candidates. The original retained passes took about 50.8 and 30.0 seconds; another garment used about 39.2 seconds; the subsequent new-sweater comparison used about 55.4 seconds. This verifies that recovery comparison now receives allowance. It still did not verify a faithful sweater. Its $14.99 partial selection was an inherited belt judgment, not a usable positive outfit and not a validated fidelity success.

Before: no sweater text recovery query.

Actual recovery examples recorded during development:

- `pale light blue cropped at waist high neckline long fitted sleeves central front zipper vertical ribbing cropped ribbed sweater sweater`
- `pale icy blue cropped at the waist high enclosed neckline long fitted ribbed sleeves narrow center-front closure; zipper or placket uncertain vertical rib knit cropped ribbed sweater sweater`
- `pale aqua blue cropped at the waist high neckline long fitted sleeves center-front zipper none visible sweater sweater`

The last example exposed an unhelpful model pattern phrase. The final query builder preserves the independent inventory's observed texture/shape and adds reference-side closure evidence instead of replacing those observations. Its offline regression tests pass; a final hosted positive case has not passed.

Selected sweater: **none verified**. Original budget: **$150, unchanged**. Fresh complete-basket cost: **unavailable, not $0**. Fidelity remains release-blocking. There is no claim of a verified matching variant, availability, shipping, taxes, US delivery, exact identity, broader retailer access, or model fine-tuning.

## Acceptance matrix

| Area | Acceptance criterion | Evidence / status |
|---|---|---|
| Sweater recovery | retained garment precedes empty accessories; new candidates receive reserved comparison time | Automated regressions pass; real reserved-pool replay performed |
| Faithful positive case | usable basket reviewed against actual reference and product images | **FAILED / release blocker:** no usable positive outfit established |
| Abstention | unrelated/unassessed candidates remain unresolved without false completeness | Automated coverage; actual fresh search abstained |
| Budgets and commitments | integer cents, defining coverage, quantities, bundles, owned/locked costs, explicit consent | Full backend suite plus new unresolved-lock reservation tests pass |
| Authentication / ownership | sign-in works; other users cannot read/edit job/look | Existing signed-in production read confirmed; automated ownership suite passes. Fresh OAuth and real second-account boundary check not performed |
| Upload / camera / Inspiration / no photo | entry points and request state preserved | Existing upload, photo-free and Inspiration fixtures pass; camera desktop entry/cancel/denial and native-phone handoff regressions added. Physical camera capture not performed |
| Feedback / correction / swaps | existing controls, revision conflict and stale-response protections work | Existing frontend/backend tests pass; normal response projection preserves necessary editing fields |
| Loading / navigation | real response stages; single flight; leave/resume; stale work cannot resurrect a view | Frontend suite passes; local browser layouts inspected with recorded real reference/evidence |
| Save / reopen / share | persistence and existing sharing restrictions remain | Existing backend integration suite passes; authenticated new-build hosted persistence/share journey not performed |
| Mobile / desktop / access | 360/390px no overflow; reachable 44px loading controls; readable light/dark; reduced motion | Browser measurements and screenshots; status/muted colors checked; reduced-motion active indicator animation is none. Not a comprehensive assistive-technology audit |
| Internal analysis | no contact sheet in loading/results; normal response excludes diagnostic crops/evidence; stored analysis intact | Browser checks, client-projection regression and loading-contract tests pass |
| Final hosted release | fresh sweater journey, positive case, merged-main revision, authenticated saved persistence | **BLOCKED:** positive fidelity gate has not passed; no merge/deploy attempted |

Local screenshots are explicitly marked as presentations of recorded actual data. They are UI evidence, not hosted authentication or fresh-search proof.

## Run locally

Use the existing repository environment and configured provider/Firebase credentials; do not create replacement credentials or change IAM.

```sh
.venv/bin/python -m unittest discover -s tests -v
npm --prefix tests/frontend test
node --check static/app.js
.venv/bin/python -m uvicorn src.main:app --reload --port 8000
```

Final automated validation: **246 backend tests and 34 frontend tests pass**, plus JavaScript syntax and diff whitespace checks.

The required positive-case gate must pass before this branch can be merged and deployed. The current production release was left unchanged. No forced merge, weakened assertion, disabled safeguard, new retailer adapter, or fine-tuning was used.
