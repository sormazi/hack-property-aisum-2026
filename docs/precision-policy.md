# Precision-first recreation policy

Implemented on a separate branch; no merge or deployment. Runtime tested: `cc87044dbe73a3fa523350e60976c7169d5a4ee2`. Read-only Cloud Run evidence showed `app-main-fede917` serving 100% of traffic (source `fede917b979f32fbc64dd37da936dda3b3119e7a`). These local results do not establish a production fix.

## Demonstrated causes

* Cream reference: generic shirt crop `[.4088,.3001,.5355,.5324]` duplicated the detailed inner-top crop `[.4,.3,.56,.56]`. The generic slot searched `black shirt`, received no visual judgment within the allowance, then selected the $14.99 slogan tee through the cheapest equal-quality fallback. An isolated historical solver reproduced the $89.53 basket. This was unassessed fallback/ranking, not evidence that vision approved the slogan. Prior PR15 actual-image testing rejected it and selected a $19.95 plain top; that earlier result is not a new whole-outfit approval.
* Gray reference: actual saved visual evidence already marked the graphic tee poor and the baggy jeans structurally different. Soft ranking still selected the least-bad retained candidates; belt/watch lacked assessments. The watch crop `[.74,.73,.81,.8]` mostly showed jacket fabric. A bounded crop expansion to `[.67,.66,.88,.87]` exposed the dark rectangular watch and rejected the round white-dial candidate in an actual-image probe. Jacket and inner shirt remain separate. A blazer listing showing a shirt on its model cannot sell that shirt as a separate product.
* White graphic shirt/red bag: the closer $12 lip-print shirt was already retained and affordable. The old title-attribute ranking favored the bikini-print result; missing retrieval or insufficient budget did not explain that shirt loss. Broad color/category matches also admitted the numbered/striped bag. The current saved look differs from that historical screenshot; historical totals are not interchangeable baselines. Required ground truth here is only user-confirmed shirt, jeans and bag; wrist jewelry remains for review, sunglasses/earrings unconfirmed.

## Contract and behavior

`matching_mode` defaults to `RECREATE_REFERENCE`. `ADAPT_TO_OCCASION` requires explicit choice and reports departures; inferred style stays tentative and never turns a blazer into a no-jeans rule. The `precision_quality` response separately reports inventory certainty, per-component MATCH/CONTRADICTION/UNKNOWN evidence, whole-outfit review, purchase unknowns and confirmed-budget feasibility. Filled slots are not accuracy claims.

The schema compares actual target regions and listing/variant images: construction, visible fit/proportions, neckline/collar/sleeves, straps, closures, spatial color, graphic motif/placement/scale, pattern, texture and hardware. Shared visible regions must support a pass. Hidden print, occluded sleeves and unobservable cuts remain unknown. Contradiction checks apply equally to every viewpoint and preserve requested graphics; no political-topic blacklist exists. Missing images, stale variants, invalid schemas and timeouts cannot pass.

`QUALITY_POLICY=shadow` is the default. `off` skips the new whole-review work and does not claim a validated recreation. `shadow` computes a strict counterfactual without presenting its basket as the recommendation. `enforce` permits only supported required pieces and retains unresolved slots. Existing plain-top/type safety remains in place; the flag is not a switch to label known-bad products faithful. Rollout stays blocked pending usable reviewed positives.

Existing beam basket selection preserves integer cents, quantities, bundles, locks and ownership. Model evidence never sets eligibility or arithmetic. Bundle evidence is scoped per component, image and variant. Locked/owned choices can remain pending assessment without replacement or repurchase. Lower price breaks comparable matches; unassessed cheap choices cannot complete an enforced basket. Unknown tax/shipping/size/delivery remain unconfirmed.

The bounded controller reranks before searching, uses supported details, and can retry one inadequate crop. It shares the existing allowance, deduplicates requests, preserves user corrections, and logs searches/errors/stops. Whole-outfit actual-image review is a final veto after all required component gates pass, never a replacement for those checks. Its cache is scoped to selected images, reference regions, evidence and context; prices are recomputed separately. Read-time checks mark unreliable legacy selections without swapping saved products. Revision-protected component edits accept normalized `crop` corrections and invalidate old evidence.

Native validated references are cropped before downsampling, including URL inputs. Only request-local reference originals are retained during comparison; candidate downloads retain thumbnails. No new shared image cache, retention policy, training/export or retailer integration. No frontend files changed; teammate loading/camera work is preserved.

## Actual evaluation

All five references decoded successfully. Original authorized references were used for the three failures, not screenshots. Two extra references are CC BY 2.0: Anastasia Pavlenko's Street fashion and Michael Ocampo's Hatsune Miku cosplay; attribution/provenance is in `benchmarks/fidelity-references.json`. Images and private saved-look/account identifiers are not committed.

| Reference | Historical saved subtotal | Strict partial subtotal | Model-accepted / tentative components | Cold / same-session warm | Model calls / downloads |
|---|---:|---:|---:|---:|---:|
| Cream | $89.53 (8 slots) | $37.00, incomplete | 3/7 | 85.007s / .129s | 6/21 |
| Gray | $76.94 | none | 0/5 | 52.601s / .102s | 6/15 |
| White graphic/red bag | $108.02 (7 slots; only 3 evaluated) | none | 0/3 | 60.536s / .025s | 3/9 |
| Licensed layered everyday | $115.82 | $11.00, incomplete | 1/9 | 85.006s / .175s | 7/20 |
| Licensed cosplay | $112.42 | none | 0/12 | 85.005s / .241s | 8/21 |

Historical snapshots differ from current evidence/inventory. The JSON additionally provides a same-pool, same-new-judgments soft-selection comparator; it is not an exact replay of old production. Three-failure model run used commit `99b98db`; licensed run used `3f2eae0`. Later native-URL, cache/bundle and generic-top changes are covered by tests, not claimed as a repeated five-case hosted evaluation.

Actual image judgments rejected the gray graphic tee, extreme jeans, tactical belt and wrong watch, plus the bikini shirt and numbered bag. Cream accepted jacket/pants/shoes still have differences (including cuff hardware and fit); they are model-only tentative approvals, not human usability labels. Inner top and other accessories remained unresolved. No complete outfit passed, so real whole-outfit model approval/veto was not reached; schema and veto behavior are fixture-tested only.

A final real gray controller run on `cc87044` took 91.159s, made 6 model calls, downloaded 22 images and searched AISUM twice. It queried `medium blue denim jeans with front fly and belt loops denim texture with faint fading pants` (10 raw/10 eligible), then `blue pants` (10 raw/8 eligible; 2 wrong-type rejections). Planner refinement was unavailable and literal fallback was logged. It stopped equivalent queries, retained all five unresolved requirements and made no recommendation. The 85s visual allowance was already consumed by errors/timeouts: recovery retrieved products but could not validate them. This demonstrates a remaining evidence/performance limit, not successful recovery. No selected bag or complete-basket price can honestly be reported for the red-bag strict run.

Across five diagnostics: **0/5 recommended outfits; 4/36 model-accepted components; zero reviewed negative IDs accepted; zero confirmed-budget violations**. No independent positive human labels, detection precision/recall, usability, preference score, representative p95 or cost per human-approved outfit is available. These references were used for tuning; a separate unseen held-out set remains necessary. This is not 100% precision and not release-ready. A positive fixture confirms the gate can accept; it does not satisfy nonzero usable human-reviewed coverage.

Predeclared finite regression gate: zero critical contradictions and zero confirmed-budget violations, plus nonzero independently reviewed usable coverage. The final requirement is unmet. Independent positive labels and held-out evaluation cannot be invented to complete it.

Observed shared gateway spend deltas were $0.048359920 (three cases), $0.046293852 (licensed cases), and $0.016193210 (controller run). Concurrent work can contribute; provider responses do not attribute dollar cost per outfit. Infrastructure cost is unknown. Warm comparisons added zero model calls/downloads, within the same process/session only; this is not a durable cache or production latency claim.

## Run locally

From the repository, install its documented dependencies and use the project virtual environment:

```sh
.venv/bin/python -m unittest discover -s tests
npm --prefix tests/frontend test
uvx ruff check --select E9,F63,F7,F82 src tests scripts
.venv/bin/python -m compileall -q src tests scripts
QUALITY_POLICY=shadow .venv/bin/python -m uvicorn src.main:app --reload --port 8000
```

Use `QUALITY_POLICY=enforce` only for explicit local evaluation. The opt-in `scripts/evaluate_precision.py --help` accepts private diagnostic pools and reference files; credentials are loaded through existing adapters. It makes real provider/model calls and writes a sanitized report. Private inputs are intentionally not distributed; fixtures run without them. Do not publish raw pools or source photos. Full recorded actual evidence is in `benchmarks/precision-results.json`.

Validation: 232 backend tests and 15 frontend tests passed, with fatal lint, compilation and whitespace checks. Covers actual regression types, unknown/occluded regions, malformed/image/variant failures, partial/whole veto, bounded retries, cache scoping, stale edits, budget consent, owned/locked items, quantities and bundles. PR15 was merged only into the old feature branch after PR14's main merge; this branch carries that safety work forward into main without altering teammate UI changes.
