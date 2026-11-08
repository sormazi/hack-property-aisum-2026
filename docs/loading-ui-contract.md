# Loading workspace contract

Backend handoff for Avinav. Initially based on `5ef7ac1`, then integrated current main `dbf6252` (camera, the fit. branding, sunset theme, Pacifico display font and lowercase navigation; Inspiration, quality gates, feedback and drawer fixes preserved). This change is a reference breakdown and honest-progress increment. It does not add asynchronous workers, cancel an external call, make new retailer integrations or change match/budget decisions.

## Existing execution model

Authenticated `POST /api/looks` accepts the existing validated creation request and returns a job ID. Authenticated `GET /api/jobs/{id}` **advances work**, not just observes it. A Firestore lease protects an advancing operation. The image-search GET can remain outstanding during detection; the next advancing GET can remain outstanding throughout the bounded quality controller. Progress persisted inside that request is not independently readable through this endpoint without another request.

The UI therefore keeps **one advancing GET in flight**, including across leave/retry/new-job generations. It waits for a prior request to settle before advancing another. It does not use a second polling loop, fabricated stage timers, streaming claims or overlapping heartbeat requests. A stale response is ignored after navigation/sign-out; a second same-job call shares the active loop. The final saved-look GET is also guarded before display. A late create response after sign-out cannot restore private session state.

Leaving stops subsequent browser polling. A request already sent may finish; closing the tab does not cancel it or guarantee completion of later stages. Resume checks the saved job. Refresh in the same tab can resume the retained session job ID. There is no server cancellation endpoint. Explicitly failed jobs offer the existing request form for a new attempt; connection failures offer resume, keeping the last inventory visible.

## Read-only extension included here

`src/jobs.py:view` adds the following owner-authenticated projection, with `progress_contract: "loading-v1"`:

| Field | Meaning / boundary |
|---|---|
| `id`, `stage`, `look_id` | Existing job ID, actual persisted stage, eventual saved-look ID. Never equate transport completion with visual match. |
| `progress_revision` | Persisted `updated_at` snapshot marker; **not** an edit revision or guaranteed per-event sequence. No job edits use it. |
| `has_reference` | Whether this request has a reference; reveals no reference URL. |
| `budget_cents` | Backend-parsed confirmed purchase budget, integer cents. Does not represent delivered total. |
| `requested_components` | Whitelisted `id`, `category`, `label`, `quantity` from the submitted request; for photo-free/resumed requests. |
| `reference_components` | At most 16 stored groups projected through the existing inventory report, with `label`, `required`, `included`, normalized `crop`, optional independent/reference regions, observable `features`, `uncertainties`, association/provenance. `required` is a basket requirement, not detection ground truth or user-confirmation evidence. |
| `reference_relationships` | Existing suspected-duplicate relationship evidence. Does not merge distinct pieces. |
| `quality_progress` | Existing stage/action/current-component/counts/stopping summary. Used only when returned; counts are not an accuracy percentage. No model reasoning or candidate pools are added. |
| `error`, `code`, `retry_after_s` | Existing failed-job information, retained alongside inventory. |
| `live_corrections_supported` | Always `false` for this contract. |
| `provisional_candidates_available` | Always `false` for this contract. |

No private bearer/signed photo URL, user/account ID, candidate URLs, provider response, credentials or internal model reasoning is added to job responses. Reference crops use the locally retained uploaded preview or the user's image URL; after a refresh/deletion with no image available, labeled placeholders replace crops. Invalid bounds never become an invented crop. The browser scales the source proportionally inside a separately clipped target region; pixels outside the supplied bounds cannot bleed into letterboxing.

## What ships now

The mobile-first waiting workspace shows the reference or requested pieces, budget, factual stage and real elapsed time. After 45 seconds it explains that the last confirmed stage is still shown; this threshold is **not an estimated completion time**. There is no fake scan or cosmetic delay.

Actual returned inventory creates numbered reference crops. Tentative/occluded/unknown details remain visible. Other observations that are not required/included are grouped for review, without changing their backend inclusion or merging them. Returned action/current-component information can label actual searching/comparing work; unsupported/unobserved states stay awaiting comparison. Card numbers, expanded details and DOM identity are retained across updates. Only the small stage live region announces stage changes; elapsed time and unchanged polls are not announced repeatedly. Reduced motion disables workspace transitions.

The same contact sheet moves into the saved-result workspace. Existing product board, whole-outfit/partial states, missing components, prices, budget conflicts, feedback, recovery and drawer controls remain authoritative. The UI never calls a filled basket a faithful recreation on its own.

## Deliberately deferred backend dependencies

1. **Product slots and provisional subtotal during work:** no selected-product snapshot is currently persisted for polling presentation. The workspace says “Current subtotal: awaiting assessed selections”; real products and subtotal appear only from the saved look. Do not substitute raw retrieval prices or thumbnails for assessed products/reference regions.
2. **Mid-request progressive events:** a dedicated read-only status/snapshot endpoint or event stream would be needed to expose actual controller updates while an advancing GET is outstanding. It needs a monotonic snapshot sequence and explicit revision/variant/reference scope, candidate-display eligibility, subtotal/budget/purchase uncertainty and stopping/error reasons. This PR does not add that endpoint or claim those events exist.
3. **Live corrections:** job mutation, revision reservation, supersession and acknowledgement are unsupported. No editable loading questionnaire or inert “priority” control is presented. Editing starts after the saved look exists.
4. **Server cancellation / durable background work:** would require a verified cancellation/worker contract. Leave is browser navigation only.

These are explicit interface review items for Avinav; no separate backend-owner chat/contact was available in this workspace. The focused read-only extension above is included for review rather than assuming undocumented support.

## Saved-result corrections and acknowledgement

Correct/review opens the existing accessible drawer. Add missing opens its existing component form. Suspected duplicates retain the existing explicit “keep separate” / “same single item” actions. Nothing is auto-merged by the contact sheet.

For schema-v2 saved looks, the one priority prompt sends the existing revision-protected `PATCH /api/looks/{id}`:

```json
{
  "revision": 4,
  "groups": [{
    "id": "shirt",
    "importance": 5,
    "automatic_importance": false,
    "attributes": {"emblem": "red lip print"}
  }]
}
```

This is an illustrative request, not an observed production event. Existing attributes are preserved. The graphic text is optional, user-authored and a **soft** preference; `must_match`, product `selected_id`, `locked`, budget and owned flags are not introduced by this control. Hard constraints remain in component details. Existing PATCH basket recalculation can rerank unlocked choices; existing locks/ownership still apply. A success acknowledgement is shown only from the returned successful revision and matching saved fields. Failure/conflict cannot invent an acknowledgement. Persisted priorities remain visible on reopen. No change is attributed to an already in-flight search.

## Verification boundaries

See [loading UI validation](loading-ui-validation.md) for controlled fixtures, browser screenshots and actual local-handler checks. The new UI has not been merged/deployed. This work does not fix the separate outfit-fidelity failures found in the preceding internet-image evaluation.
