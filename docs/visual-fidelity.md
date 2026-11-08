# Image-to-reference fidelity and recommendation ranking

Base: main `9ed04db`; PR #7 (optional photos/inspiration) merged during implementation
and main `849ed89` was integrated before deployment. Main later advanced through
PR #10 and the 107-photo Inspiration updates; final source also incorporates `14aa56f`.
Both photo and pieces-only
creation, Inspiration navigation and teammate tests are preserved. This branch adapts the merged recovery, quantities, bundles, ownership,
locking, budget consent, saved looks and drawer flows; it does not replace them.

## Diagnosed failures

The authenticated screenshot look had a $150 confirmed budget, $66.69 selected
subtotal and $83.31 remaining. Its shirt pool already contained the $12 lip-print
listing at index 3 and the $7 bikini-print listing at index 0. The lip listing's
image-search value was 0.753 vs bikini 0.721, but the backend did not use image
relevance. These are source values, not calibrated/cross-call similarity scores.

The actual cause was **title evidence before visual comparison**: “white” in the
bikini title gave quality `(1,0,0,0)`; the lip listing had `(0,0,0,-1)` because its
title did not establish white. Both remained in the shortlist. No candidate-image
comparison existed. Retained-list order then broke equal-evidence ties before
price. A $5 upgrade was affordable, so the confirmed budget did not cause this
shirt failure; there is no evidence that the beam pruned that shirt out.

The bag pool similarly ranked a striped number-print $11.30 bag and plain shoulder
bags alike on red/strap title claims. Earlier all-shoe rejection and missed recovery
were already fixed by PR #8; recovery now retrieved bags, but ranking still lacked
actual image-to-image graphic/shape evidence. Old query strings absent from old
logs are not reconstructed.

## Implemented

- `src/visual.py` runs the actually exercised `deepseek-v4.1-flash` multimodal gateway
  path. A random-image transcription previously verified image input; actual
  reference/candidate garment comparisons were run here. No image encoder or trained
  weights are claimed. Compute inspected: 24 GiB local memory; comparison inference
  uses the existing gateway. Other gateway/model configurations stay disabled until
  their image path is verified.
- The primary comparison is the reference component crop, never the entire scene.
  Candidates use their actual listing image, or selected-variant image when supplied.
  Missing/wrong variants, unavailable images, absent/tiny crops and unisolatable
  candidate foregrounds remain unassessed. People/skin/pose/background are explicitly
  excluded. Reference occlusion is separate from candidate foreground visibility.
- Validated ordinal judgments cover type/structure, silhouette/fit, color placement,
  graphic/motif shape/placement/scale, pattern/texture/hardware and distinctive details.
  Differences, similarities, unknowns, model, image hash, crop-derived reference key,
  variant and preprocessing version are attributable. Raw model axes are retained;
  recognized uncertainty terms normalize conservatively to unknown, never to matches.
  Invalid rows are quarantined individually; they cannot erase valid sibling rows.
  No probability, identity verification or fabricated visual score is produced.
- Backend ordering puts explicit reference feedback, ordinal visual evidence and
  actual observed differences before title claims and price. Critical graphic/type
  contradictions cannot receive a high effective grade. Visually comparable evidence
  prefers cheaper baskets. Prominence/distinctiveness informs importance, with a
  user override. Required components, quantities, bundle purchase lines, locks,
  ownership, eligibility and exact integer budget arithmetic remain hard constraints.
- High-fidelity candidates survive offer/beam pruning; useful image-source rows stay
  alongside text rows. The beam remains bounded (192 states, best/cheapest diversity)
  and is tested against an independently enumerated small-pool oracle. Large pools
  remain approximate, not catalog-wide optima.
- Rerank retrieved candidates first. Missing slots still use bounded multi-query
  recovery, including all-rejected pools. Adequate candidates need no additional
  quality search; known poor pools can expand. Visual failures are distinct from
  evidence of poor retrieval. Confirmed anchors and budget consent remain intact.
- Four concurrent downloads and three concurrent comparisons, four candidates per
  comparison, three prominent unlocked components and eight candidates/component
  bound initial comparison work. One session has an 85-second active comparison
  allowance across the two passes. Each model call is bounded; queued work stops
  when a saved-look revision is superseded, and stale results never overwrite edits.
  Required components not visually compared are explicitly reported as such; all
  still undergo eligibility and basket constraints. Fidelity coverage is not claimed
  complete merely because all purchase slots are filled.
- Request-scoped image/query deduplication, connection reuse and comparison caching
  avoid repeated work. Warm reuse keys include decoded image, crop, model, variant
  and preprocessing version. Raw reference/candidate images remain in request memory
  only. Saved private looks may retain comparison evidence, not image bytes. Reference
  uploads are erased after comparison/job completion; no silent photo-retention or
  cross-user/bulk catalog cache is introduced. Quotes/stock evidence is not reused as
  current purchase confirmation by the visual cache.
- Saved looks can re-upload a reference to compare their existing candidates through
  `POST /api/looks/{id}/assess`. Revision/lease/owner controls and three visual runs
  bound spending. This avoids rebuilding the look. Existing uploads, auth and adapter
  boundaries are reused; no retailer is activated.
- Explicit resettable “This is closer”, “Wrong graphic/shape/color” and “Too expensive”
  feedback is scoped to this look/reference, not a global preference or purchase.
  A $12-over-$7 user pair outranks automatic judgments only for that reference and
  only when deterministic constraints permit it. Locks/ownership still win.
- Distinct feasible closest-retained and lower-cost baskets are offered when they
  differ, with concrete image differences or explicit unknown fidelity. Owned pieces
  are honored and labeled in the closest option; no redundant owned variant is
  invented. Selecting a basket is an explicit revision-protected action; budget is
  never changed. Image comparisons, title evidence and purchase verification remain
  separate. Feedback and comparison controls preserve the existing save/conflict UI.

## Real measurements and limits

See `benchmarks/fidelity-diagnostic-results.json` for attributable before/after data.
The authorized original photo and saved candidate pools were used; private images
and raw pools are not committed. A complete exploratory run selected the $12 lip
shirt and $18.10 glossy plain shoulder bag: **$78.49**, vs original **$66.69**.
The bag is brighter/glossier, with different shape and a hanging charm; the shirt's
lip motif differs from the apparent paired clip-like reference motif. Neither is
identical. The user prefers the lip alternative over bikini for this reference.

Three repeated cold diagnostic runs during adapter development exposed instability:
automatic shirt-pair agreement was **1 of 3**, and the wrong graphic bag still won
one run when image judgments were invalid/unusable. Baskets were $104.49, $71.69 and
$79.38. These failures motivated per-row schema quarantine and clearer foreground/
occlusion semantics. This is not a robust automatic-quality success claim.

Replaying the user's explicit shirt pair plus the request's wrong-graphic bag flag
on those same observations selected the lip shirt in all three constrained baskets,
at **$78.49, $78.49 and $84.38**, preserving $150 and all retained requirements. This
is a separate feedback condition, not automatic model accuracy or a held-out test.
No false exact claim or confirmed-budget violation occurred in those runs.

Cold comparison p50 **60.84 s**, nearest-rank p95 **75.43 s** (only 3 repeats of one
reference); warm same-request p50 **0.013 s**, p95 **0.155 s** (15 cache reuses, zero
extra model calls). First usable model judgments arrived at about 12–32 s, not a
quality-reviewed complete outfit. Model cost observed on the shared gateway increased
by **$0.02772872** across that diagnostic window; concurrent activity/reporting delay
can affect it. It is not attributable per-outfit cost, retailer cost or infrastructure
billing. Cost per successfully human-reviewed outfit remains unknown.

These timings concern diagnostic adapter revisions, not a representative production
p95 or a before/after end-to-end speed claim. Stage timing, comparison coverage,
provider errors, schema fields and reported token usage are instrumented in the final
pipeline. Engineering goals after observing this baseline: first provisional useful
comparison within 15 s, comparison-stage p50 <=45 s and p95 <=90 s without sacrificing
required-piece checks. They are goals, not achieved service levels.

## Benchmark repair and methodology

The previous 20-reference run had 0 retrieval successes and no human-reviewed
inventories. Full-size originals now hit rate limits in the local preflight. Small
source-page-linked 500px preview assets for the everyday and Miku diagnostic cases
both decode locally using the explicit curl transport. The old original URLs remain
for reproducibility. Direct AISUM retrieval of these two previews still returned
DOWNLOAD_ERROR. Authorized-upload journeys and deployment evidence are recorded in
`docs/visual-hosted-validation.md` after execution; failures are never relabeled as
visual accuracy. The remaining 18 sources need resolved/reachable assets and review.

Source/permission details: [everyday photo by Anastasia Pavlenko](https://commons.wikimedia.org/wiki/File:Street_fashion_(27305297617).jpg)
and [Miku cosplay photo by Michael Ocampo](https://commons.wikimedia.org/wiki/File:Hatsune_Miku_coser_at_Anime_Expo_20150704_1.jpg),
both CC BY 2.0; diagnostic previews are resized source versions, not endorsed uses.
`benchmarks/fidelity-review.json` contains assistant-reviewed visible inventories,
not independent human ground truth. The user's shirt pair is a human preference
label; other grades and complete inventories still need independent human review.
No true matching identities or general visual-accuracy percentage is established.

The harness separates retrieval, reranking, basket selection and detection. It supports
ordinal pair agreement and graded-label nDCG; true-identity top-k, graded human nDCG,
inventory precision/recall and complete-outfit human preference remain null until
appropriate labels exist. [DeepFashion2's official retrieval protocol](https://github.com/switchablenorms/DeepFashion2/blob/master/evaluation/evaluation.md)
informs item-level candidate evaluation; it does not validate bags, jewelry, cosplay,
our catalog or this product. Published scores are not transferred. No Google Lens
comparison, second independent reviewer or fine-tuning is claimed. The user reference
is a diagnostic tuning case; held-out evaluation and broader datasets remain pending.

## Final hosted outcome

Normal hosted comparison selected the $12 lip shirt and $23.99 plain shoulder bag in
an unchanged $150 basket totaling $108.02. The higher subtotal includes a $39.99 pants
choice; those extra visual judgments remain tentative. Two licensed upload journeys
retrieved products successfully but exposed real inventory/style failures, a fee
listing and a ring/earring mismatch. Final guards reject those listings and downgrade
invalid saved results rather than silently swapping items or claiming completeness.
Final source passed 124 backend and 15 UI tests. See [exact hosted timings, costs,
remaining failures and release status](visual-hosted-validation.md).

## Run locally

From the repository root with the existing ignored `.env`:

```sh
.venv/bin/python -m unittest discover -s tests -v
npm --prefix tests/frontend ci --ignore-scripts
npm --prefix tests/frontend test
.venv/bin/python -m uvicorn src.main:app --reload --port 8000
```

Open a saved look, use the reference re-upload control to compare retained candidates,
then review each component's image differences and feedback actions. “This is closer”
records a pair; “Choose this” remains a manual swap, not implicit feedback or purchase.
Use Reset to remove reference feedback.

```sh
.venv/bin/python scripts/preflight_references.py \
  --manifest benchmarks/fidelity-references.json \
  --transport curl --output benchmark-runs/preflight
.venv/bin/python scripts/benchmark.py --live --baseline PATH_TO_BASELINE \
  --manifest benchmarks/fidelity-references.json \
  --preflight-report benchmark-runs/preflight/preflight.json
.venv/bin/python scripts/benchmark_fidelity.py --live \
  --pool PRIVATE_SAVED_POOL_JSON --reference AUTHORIZED_REFERENCE_JPEG \
  --baseline PATH_TO_BASELINE --repeats 3 --output benchmark-runs/fidelity
```

No workspace-specific paths or credentials are embedded. Live flags consume shared
provider/model credits. Reports and temporary images stay in ignored benchmark-runs.
