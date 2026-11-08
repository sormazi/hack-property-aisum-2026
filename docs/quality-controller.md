# Evidence-driven quality controller

## Scope and diagnosis

Baseline inspected: main `14f0cbc`; no open PRs at task start. Existing recovery,
VisualSession, eligibility, feedback, basket solver, Google sign-in/privacy notices
and AISUM adapter remain in place. No loading, camera, hologram or other frontend
files are changed. No merge/deployment is requested for this PR.

The visual-fidelity/hosted-validation reports agree with current code: comparisons
are ordinal and limited to three targets per pass, 8 candidates each, with a shared
85-second visual allowance. The old quality_result compared candidates, selected,
and optionally ran one broad refinement then a second comparison. Its quality_request
condition could retrieve again solely because explicit component/character details
existed, even with adequate retained evidence. Recovery could stop at
eligible_complete_basket_found: eligibility/filled slots are not image fidelity.
Its multi-query loop could collect several responses before reassessing their images.
Query caching existed only within that invocation, and repeating refinement replanned.

New src/quality.py validates every assessment through ComponentQuality. Eligibility
rejections carry REJECT_INVALID and their original reasons; the component's next
useful action can still be RETRIEVE. No eligible candidate triggers retrieval;
uncompared retained candidates get RERANK before more search; an assessed material
mismatch triggers REFINE_QUERY. Useful retained evidence goes to the existing basket
optimizer. Uncertain/missing visual evidence requests optional review, never a match. Unknown axes cannot establish suitability. Written differences that contradict favorable structured axes also request review instead of silently accepting the grade.
Owned/locked choices are preserved and their unresolved evidence disclosed. A suitable
retained result is tentative similarity, not identity or purchase verification.

The controller uses one schema-validated planner invocation shared across all targets,
then one query/response at a time, reassessing before another. Detail queries use
observable reference color/shape/strap/pattern, with existing confirmed anchors.
External product prose is never used as control instructions. Missing required pieces
precede optional improvements; round-robin turns prevent the first few targets from
starving later missing requirements. Prominence and explicit user priorities break
ties. The existing solver owns integer budgets, quantities, bundles, ownership and
locks. No automatic budget consent is introduced.

Two consecutive steps with no candidate-ID novelty, usable ordinal-evidence change,
or selected-basket/cost change stop that component. Exhausted equivalent queries,
search allowance, visual allowance, provider errors and budget/purchase constraints
have distinct reasons. Novelty is not proof of visual improvement: new candidates
must still pass eligibility and comparison. Uncertainty alone does not justify more
retrieval. Earlier valid selections receive shortlist protection; failed responses
leave prior pools intact. Provider timeouts produce truthful partial results.

## Limits, concurrency and measurement

Production bounds remain 32 actual text calls / 95 seconds cumulative recovery, shared
85 seconds of visual work; at most 4 comparison passes. Planner work is inside the
recovery timeout, invoked at most once. Each refinement executes one query; every
actual attempt counts even if the provider rejects it. Comparison uses the existing
3-call / 4-download semaphores, batches up to 3 independent components, reused HTTP
connections and one private request session. The same AISUM client is reused across
controller steps. Equivalent normalized query/cap pairs reuse responses; per-component
query attempts prevent loops. Images/comparisons retain existing hash/crop/model/
version/variant keys and superseded-work cancellation. Raw images are erased from
request memory at exit; no shared private-image cache or retention policy changes.
Cached visual judgments never turn price/stock/shipping evidence into current quotes.

A revision/lease callback checks before and after external work and before progress
publication. Saved-look edits/locks retain the existing endpoint transaction guards.
Read-time quality assessments are recomputed after edits; execution stopping reasons
are preserved only while their evidence/constraint fingerprint remains unchanged.
No public shared-look schema expansion or private reference URL exposure is added.

Stage telemetry separates eligibility/selection, visual work and recovery; initial
inventory/retrieval timings remain in existing job filters. Visual model calls,
planner invocations, provider attempts, downloads/cache hits, failures, queries and
concrete rejections are attributable events. Reported tokens remain in visual logs.
Price is merchant basket cost, not API spend. Cost is null unless actually attributable;
a shared gateway balance delta includes concurrent activity and is not cost per outfit.
Small samples do not support representative p95 or accuracy claims.

## Progress contract (additive v1)

Existing job stages/fields remain compatible. GET /api/jobs/{id} adds quality_progress;
completed looks add quality_assessments, quality_progress, quality_controller and a
quality_scope fingerprint. No frontend change is required. The fingerprint is only
for invalidating a saved gate, not a visual feature cache or cross-user identifier.

```json
{
  "id": "job-id",
  "stage": "refining",
  "quality_progress": {
    "version": "quality-controller-v1",
    "stage": "quality_control",
    "status": "provisional",
    "completed_components": 1,
    "total_components": 3,
    "current_component_id": "bag",
    "current_action": "REFINE_QUERY",
    "unresolved_component_ids": ["bag", "shirt"],
    "stopping_reason": null,
    "message": "Searching for an observed missing detail."
  }
}
```

Initial total_components is null until inventory exists. Counts refer to known
included components with adequate retained evidence, not detection recall or model
accuracy; uncertain references stay unresolved. Final status means execution ended,
not that all components match. A completed result can retain unresolved components.

```json
{
  "component_id": "bag",
  "required": true,
  "reference": {
    "detected": true,
    "crop": [0.1, 0.3, 0.4, 0.7],
    "details": {"color": "red", "pattern": "plain"},
    "attributes": {},
    "provenance": "image_model_observation",
    "requirement_provenance": "user_confirmed_for_original_photo",
    "confirmed_attributes": []
  },
  "eligible_candidate_count": 2,
  "rejections": [],
  "visual_status": "assessed",
  "differences": ["Large number graphic absent from reference"],
  "missing_evidence": ["Variant not verified"],
  "constraints": {
    "locked": false, "owned": false, "quantity": 1,
    "selected_id": "example-id", "missing": false,
    "budget_feasible": true, "confirmed_budget_cents": 15000,
    "basket_subtotal_cents": 6669, "purchase_unknown_fields": ["shipping", "tax"]
  },
  "action": "STOP",
  "reason": "no_novel_candidates_evidence_or_basket_change",
  "unresolved": true,
  "correction": {
    "component_id": "bag", "fields": ["category", "reference_features", "must_match"],
    "optional": true
  }
}
```

These are illustrative contract examples, not claimed live events. Corrections use
existing revision-protected look edits, recovery and reupload/assess endpoints. There
is no new autonomous frontend action. quality_controller.events is bounded to 128
short factual events; no chain-of-thought, credential or private reference URL.

Jobs remain **refresh-driven**: a GET advances a persisted stage under its Firestore
lease. Work already in that HTTP request may finish after a disconnect, but no new
background worker or guaranteed browser-closed execution is implemented. Another
poll can observe a held lease; abandoned external calls fail safely after expiry
rather than duplicating an ambiguous charge. Do not animate fake percentage progress
or claim durable autonomous continuation. Shru can consume the additive fields later.

## Evaluation and remaining dependencies

See benchmarks/controller-evaluation.json and the task report for measured outcomes.
Five diagnostic conditions use only three accessible images: authorized original,
licensed layered everyday and licensed Miku preview; original wrist ambiguity and a
tight-budget variant reuse the original image. This is **not five independent,
human-reviewed references**. Original required shirt/jeans/red shoulder bag and the
lip-over-bikini pair are user-confirmed only for that photo. Both wrists have visible
jewelry but count/type are unknown; earrings/sunglasses are unconfirmed and excluded
from its confirmed-required evaluation basket. No confirmed piece is dropped to fit
a cap. Other inventories are assistant reviews, not independent human ground truth.
The original lip graphic still differs from the reference; no identity label exists.
Source licenses/provenance are retained in fidelity-references.json.

Saved-pool replay uses only actual recorded judgments and actual product snapshots.
Network/model calls are disabled there; attempted decisions are counted separately
from actual calls. A separate --live run calls the real backend/provider/model using
the authorized original, without deploying or altering production records. It is
not a hosted journey, not a held-out test, and not a quality success merely because
the pipeline finishes. No unreviewed result is promoted to human-approved ground truth.
Missing independent review and two additional independent reference images remain
precise evaluation dependencies; they do not block backend implementation/tests.

```sh
.venv/bin/python -m unittest discover -s tests -q
npm test --prefix tests/frontend
uvx ruff check --select E9,F63,F7,F82 src tests scripts
.venv/bin/python scripts/evaluate_controller.py --private-dir /path/to/private-evidence \
  --original-image /path/to/authorized-original.jpeg --output /path/to/report.json
# Add --live only for an authorized paid run with verified existing credentials.
```

No training weights, end-user feedback export, bulk catalog extraction, new retailer
or privacy/IAM change is introduced. Repository stays private. A small tested beam
remains an approximation; detecting/merging background and duplicate components and
obtaining consistently faithful costume matches remain open accuracy work.

## Validation record

Runtime/controller commit: `86dbc0b4dfcb042b2f1abeba984adca94cbf929f`.
181 backend tests and 15 frontend tests pass. Fatal lint, compilation and whitespace
checks pass. New tests cover query/result deduplication, batched comparison choices,
per-target failure isolation, exhausted allowances, unknown/contradictory evidence,
progress finality and read-time invalidation, alongside the existing revision, bundle,
quantity, ownership and budget suite. Two old job fixtures now provide an actual
component title (Brown shoe), since the controller deliberately applies existing
hard eligibility instead of relying on the legacy selector's unchecked generic title.
No eligibility rule was weakened to preserve those fixtures.

The implementation is on its own branch and the repository remains private. No UI
source file, deployment configuration, sign-in/privacy behavior, retention policy or
training dataset is modified. Final benchmark records and PR describe replay, paid
local runs and previously hosted validation separately.

## Measured results

Five saved-evidence conditions replay the exact same pools on baseline and controller:

| Condition | Baseline cost | Controller cost | Outcome |
|---|---:|---:|---|
| Original, three user-confirmed requirements | $75.98 | $75.98 | Saved lip preference retained; concrete differences require review |
| Layered everyday | $104.82, incomplete | $104.82, incomplete | Ring absent after wrong-earring rejection; duplicate belt inventory still unresolved |
| Original, ambiguous wrist jewelry | $75.98 | $75.98 | Same three required pieces; wrist count/type not ground truth, earrings/glasses unconfirmed |
| Miku preview | $120.32 | $120.32 | Filled basket remains a costume fidelity failure; unassessed/contradictory evidence requests review |
| Original, $50 cap | $40.53 | $40.53 | All three confirmed requirements retained under cap; fidelity remains unresolved |

Replay does not invent new comparison observations or provider responses: all actual
network/model calls are zero there. Baseline versus controller retrieval *intent*
counts are distinct from actual calls: the costume replay avoids the baseline's
unnecessary retrieval intent and asks for review. No human improvement score follows
from unchanged selections. Case-level CPU timings and decisions are in the JSON;
these are not end-to-end latency or warm visual-cache benchmarks.

A separate paired **fresh local backend** run at runtime commit `6efca6d` used the same
initial three-piece pool and authorized original image on both sides. It deliberately
measures automatic ranking without saved reference_feedback; the labeled saved-pool
condition above separately measures the user's reference-specific correction. It
uses baseline 14f0cbc orchestration with common adapters, and independent stochastic
model draws, so it cannot isolate a causal visual-accuracy improvement.

| Measurement | Baseline orchestration | Adaptive controller |
|---|---:|---:|
| Full confirmed three-piece basket | $55.27 | $65.09 |
| Elapsed | 94.865 s | 64.664 s |
| Actual AISUM text calls | 5 | 4 |
| Visual model calls | 7 | 6 |
| Planner invocations | 1 | 1 |
| Image downloads | 24 | 22 |
| Cold comparison pass | 81.764 s | 56.149 s |
| Subsequent comparison passes | 3.239 s, mixed cache/new work | 0.007 / 0.008 / 0.008 s, cache-only |

Baseline selected `1555_sz260514171853230379780` jeans,
`1555_st260807130487927280225` heart-print shirt, and
`1555_sg260513232151599478818` glossy red underarm bag. Controller selected
`1505_B0B36YZX28` jeans, the wrong `1555_sz260317095578127210969` bikini-print shirt,
and that same bag. **The controller selection is not a fidelity improvement.** Shirt
evidence was unusable, so the gate requested review. The bag judgment reported
brighter/glossier color and dangling charms absent from the reference, so it also
requested review. Pants mismatch searches stopped when equivalent query choices
were exhausted. No required piece was dropped and neither run exceeded $150.

The controller's pants queries were:
1. medium-to-dark blue denim wide-leg pants
2. medium-to-dark blue denim wide-leg pants high-waisted full-length
3. blue denim wide-leg high-waisted full-length trousers
4. blue pants

The baseline searched three white/red graphic shirt queries and two red shoulder-bag
queries; full attributable strings, selected products, differences and states are in
the JSON. Automatic shirt agreement remains unreliable when usable image evidence
is missing. The explicitly labeled saved-pool replay still selects the lip shirt;
no global lip-print preference or identical-identity claim is introduced.

Shared gateway spend during the combined paired window was $3.590387922 →
$3.623881446, delta **$0.033493524**. This is not an attributable per-outfit charge,
and no outfit was independently human-approved, so cost per successful outfit is
unknown. Earlier development runs (76.404 s and 96.224 s) are labeled separately and
not pooled into representative p95 or quality claims. Cache-only micro-pass timings
are not warm request latency; a new request still downloads/validates volatile
evidence. A representative cold/warm distribution remains unmeasured.

The paired trace exposed a real gap: novel retrieval candidates could sit behind the
same eight cached comparison candidates. Final fix `86dbc0b` places novel retained
IDs first within the unchanged eight-candidate cap, while preserving the selected
older candidate and its prior judgments. A dedicated rank-level regression verifies
this, and all final checks pass. **No post-fix paid live quality success is claimed.**
No hosted run, deployment, new training, feedback dataset export or new retailer was
performed for this PR. Independent review and two additional independent reference
photos are still needed for the requested five-reviewed-reference evaluation.
