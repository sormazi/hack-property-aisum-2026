# Hosted validation and release record

## Tested behavior

Image-comparison engine hosted journeys ran on `4f2c8da69d7fc55d823d8b27bf9d5d0996238c69`
(`app-visual-4f2c8da`), through normal signed-in UI flows, with real AISUM and model
responses. No auth bypass or replacement fixture endpoint was used. Final validation
fixes are in tested source `fa239fe45018b80817518e599c845247843eedc8`, which includes
main `14aa56f` and the 107-photo Inspiration updates. Final rollout verification is
recorded below after execution. The final source passed 124 backend and 15 frontend
tests, JavaScript syntax, Python compilation, selected fatal-error lint and diff checks.

### Original screenshot look

- Re-uploaded the same authorized original photo to compare **existing candidates**;
  this was a reranking journey, not new retrieval. Reference images were actually
  downloaded/cropped and candidate images actually compared.
- The live result selected the **$12 lip shirt**, **$23.99 plain burgundy/red flap
  shoulder bag**, and **$39.99 jeans**; full retained basket **$108.02** under the
  unchanged **$150** budget. Before: bikini shirt $7, numbered bag $11.30, jeans
  $16.35, total $66.69. A shirt-only upgrade would have been $71.69; retaining the
  original pants with both shirt/bag upgrades would be $84.38. The extra $23.64 for
  pants is an image-judgment decision, not a required price increase. User locks can
  preserve a current item.
- The image judgment described the old pants as more bootcut/flared than the
  reference and the new pair as straighter/relaxed. It described the plain bag as
  more structured, with a visible silver clasp absent/unclear in the reference.
  The lip motif still differs from the apparent clip-like original motif. This is
  a closer alternative, not identical identity or a verified purchasable variant.
- The engine assessed three prominent components and explicitly left four minor
  required components visually unassessed. All seven retained purchase requirements
  remained included; filling them is not proof of complete reference detection.
- Server comparison time was **84.723 s**; upload-response to comparison-response
  time was **86.338 s**. Six model calls and 23 image downloads were recorded.
  One invalid candidate judgment was quarantined; it did not erase other rows.
- Manual swap to bikini reduced the total by exactly $5 to $103.02. “This is closer”
  on the lip alternative recorded the user's explicit pair and restored $108.02,
  retaining $150. The feedback remained reference-specific; no purchase was inferred.
- The separate lower-cost basket was $37.08 with five concrete differences/unknown
  fidelity trade-offs. It was displayed as an explicit choice, not auto-applied.
- The new feedback flow initially left an older swap notice visible. The final source
  replaces that stale notice with reference-feedback confirmation. Cached old HTML
  was also observed; final root/shared HTML is no-store and asset versions were bumped.

### Licensed everyday and cosplay upload journeys

The source-linked Commons previews decode locally, but direct provider fetches failed.
Uploading them through the existing authorized private-reference route resulted in
**two real image-provider retrieval successes**. This repairs transport for this small
set; it does not repair all 20 sources or prove visual quality.

| Case | Upload-response to saved-look response | Image provider | Independent inventory | Retained slots | Recorded subtotal |
|---|---:|---:|---:|---:|---:|
| Miku cosplay preview | 166.002 s | 3.434 s | 44.419 s | 12 | $112.42 |
| Everyday layered outfit | 132.629 s | 3.822 s | 27.408 s | 9 | $115.82 |

These are only two post-upload end-to-end timings (median 149.315 s, nearest-rank
p95 166.002 s); neither is a human-approved outfit. Comparison work consumed about
85 seconds over two passes per case. No representative service-level claim follows.
Both completed reference URLs returned **404** afterward, verifying access revocation.
App deletion is attempted by the existing upload handler; backup/provider retention
is not established by those HTTP checks.

**Both outfits remain fidelity failures requiring review.** The cosplay inventory
included background/overlapping garment detections and ordinary fashion substitutes,
not a reliably matched Miku costume. One shoe listing was only an “extra fee”. The
everyday inventory included duplicate belts; a ring slot selected an earring listing,
and a martial-arts belt was treated as a generic black belt. Correct subtotal and
filled slots do not establish outfit completeness or visual accuracy.

The fee and affirmative ring/earring type failures now have deterministic rejection
rules and regression tests. Final read-time validation also downgrades previously
saved invalid selections without silently swapping them or changing their budget.
Local replay of those saved responses reports a missing shoe for the fee selection
and a missing ring for the earring selection. Mixed-quantity tests retain valid units
and report only missing units. A local complete-basket replay can replace the fee
from the retained pool at $120.32, but that is not a new human-approved hosted costume.

The cosplay test also revealed that coarse equal prominence tiers could spend visual
comparison work on shoes/legwear before the wig. Final source uses region area,
distinctive details and costume type with explicit automatic/manual importance
controls. The new priority rule is fixture-tested; a fresh full costume quality run
under that final ordering remains pending. No required component was silently dropped
to make either diagnostic appear complete. Duplicate/layer resolution and primary
subject detection remain substantive open work.

## Cost and accuracy limits

The hosted window's shared-gateway spend was **$2.729499172 → $3.050140072**, observed
delta **$0.320640900**. Concurrent team activity, credit changes and reporting delay
prevent attributing all of it to these journeys. This is not infrastructure billing,
merchant cost or cost per successful human-reviewed outfit. No additional adapter or
training was activated.

The earlier repeated diagnostic measurements and failures are preserved in
`benchmarks/fidelity-diagnostic-results.json`; hosted results are separately sanitized
in `benchmarks/fidelity-hosted-results.json`. Private photos, bearer URLs, account IDs,
credentials and complete raw candidate pools are not committed. Gateway/provider
retention is outside this app's direct verification; existing event/API rules apply.
No persistent shared raw-image cache or bulk catalog export was introduced.

True identity top-k, independently graded nDCG, reviewed inventory precision/recall,
complete-outfit human preference and a held-out accuracy result remain unmeasured.
The user's shirt pair is a reference-specific label; it does not establish a universal
lip-print preference. No Google Lens superiority or calibrated confidence is claimed.

## Deployment

Initial release and real journeys used the existing approved Cloud Shell route with
runtime identity, environment and access preserved. Runtime environment hashes matched
before/after the initial visual deployment. A later deployment was rejected with a
Cloud Run resource-version conflict during concurrent teammate changes; no IAM bypass
or forced overwrite was attempted. Latest main was then merged, preserving the newer
Inspiration work, before the final retry.

Final deployment verified: `app-visual-0d526de` serves 100% of traffic from tested code
`0d526de27ed409ec3d889e1f92b7b930c8d11d8d`. Immediate prior rollback revision:
`app-visual-fa239fe` (previous main: `app-main-14aa56f`). Base archive SHA256:
`5124df10c5ca6edb3186f3dfc4d32c5b8cc15d0838dd302f78b7e414f08a142f`.
Runtime environment hashes matched immediately before/after; runtime identity remained
`248372977740-compute@developer.gserviceaccount.com`. Root returns 200/no-store,
and deployed app.js, style.css and inspo.js byte-match the tested checkout. Private
feedback/assessment endpoints return 401 without authentication. Normal authenticated
reload retains the $108.02 original-photo selection, $150 cap and explicit uncertainty.
These final smoke checks do not constitute fresh full model journeys under the revised
prominence ordering. No merge of the follow-up fixes was performed by this task;
PR #10 was merged externally while work continued. The final two-line saved-look correction was applied to that base and verified with
SHA256 `5e8aac1c21ae73b0d041e66154549d00f6a6143a075e6ecddad7616bd8ad4c3d`
for src/looks.py before deployment. It clears stale complete-subtotal and search-stop
messages when a saved selection is rejected. Later report/test commits do not change
runtime code.

## Subsequent teammate integration

Main advanced again to `084035a` with hologram/garment features after deployment.
The follow-up PR includes that main via integration commit `0dedf32`; conflicts were
resolved by preserving garment caching and root/shared HTML no-store behavior, and
bumping asset versions. The combined checkout passes 157 backend and 15 frontend
tests, fatal lint, JS syntax and whitespace checks. That later hologram integration
is not included in the observed `app-visual-0d526de` deployment and was not exercised
by the three hosted visual journeys. This distinction prevents reporting later main
as live without evidence. The live final everyday reload shows the rejected ring
missing at $104.82 with no stale complete-subtotal claim.
