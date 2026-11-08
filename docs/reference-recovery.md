# Reference inventory and retrieval recovery

This change is stacked on PR #6 (`codex/integration-reliability-benchmark`), after
inspecting main `c1c16cd`. It preserves that work and the merged outfit UI. It does
not deploy or merge either branch. Another optional-photo branch is left untouched.

## Behavior

- Build an inventory before selection, retaining provider regions, independent
  regions when available, detection IDs, tentative observations and unknowns for
  color, shape, proportions, strap, pattern and placement. Model observations never
  become user-confirmed must-match constraints. Completeness stays unverified.
- Attempt an independent image inventory only through the exact gateway/model whose
  multimodal path passed a random six-character image-transcription probe. Other
  configurations remain disabled until verified. Strict schemas reject malformed
  observations; failures and missing capabilities remain visible. Passing OCR does
  not prove clothing-recognition accuracy.
- Up to sixteen components are supported. More provider detections produce an
  explicit review error rather than silently truncating the outfit. Nearby jewelry
  regions are review suggestions, not automatic duplicate removal. Users can keep
  separate items or explicitly confirm the same single item; locks, ownership,
  quantity and conflicting constraints prevent unsafe merges.
- Recovery targets zero **eligible** candidates, including nonempty wrong-type
  pools. Required missing pieces, importance and region prominence precede covered
  accessories. Round-robin attempts avoid the old first-three cutoff. Each component
  can use up to four queries, plus one shared bundle attempt, within 32 provider calls
  and a 95-second search deadline; each provider call has a 12-second bound. The
  schema-validated planner has its own 22-second bound. Budget math and eligibility
  stay in backend code. Confirmed query anchors survive broadening.
- Reference-supported shoulder-bag queries broaden optional words; burgundy wording
  is never introduced without supporting color evidence. Listing-title claims can
  support or contradict reference observations, but are not visual similarity scores
  or product identity verification. Unknown listing details stay unknown.
- Recompute residual caps and the whole basket after responses. Owned/locked pieces
  retain existing handling; bundles have explicit coverage and one purchase line.
  Every component remains required by default. Only an explicit user action makes
  one optional. Optional items do not reserve budget ahead of required pieces.
- Log queries, raw/eligible counts, rejection reasons, provider errors, elapsed time
  and stopping reasons. Missing components remain visible with distinct search,
  rejection, budget and unsearched states. No automatic budget increase occurs.
- Saved looks have a revision-protected `POST /api/looks/{id}/recover` action,
  optionally scoped to `component_id`. A lease prevents duplicate calls; concurrent
  edits win. Three additional search runs per saved look bound external spending.
  The UI offers Search again, reference corrections, adding a required missing piece
  and jewelry review without rebuilding the look.

## Real regression evaluation

The original user photo (`images.jpeg`, 415×739) was accessible. No new screenshot
was attached to this request. Diagnosis also used the authenticated saved result,
not just the earlier screenshot. The private photo and saved account data are not
committed.

Before: $150 budget, $46.88 partial basket, missing bag. All six image candidates for
its red-bag region were shoes, rejected for wrong component type. The saved history
records three bracelet text searches, each capped at $143, and no bag text recovery.
It did not retain the exact old query strings; those cannot be reconstructed honestly.
The old nonempty-pool check and three-target cutoff explain the observed recovery
failure. Why the upstream image provider returned shoes remains unknown.

Jewelry: one region covers the opposite wrist; two small adjacent regions cover the
other wrist with little overlap. Stacked jewelry is plausible, but this resolution
cannot establish exact count. All three remain required until explicitly corrected.

A first local replay of the real saved pools with live AISUM text recovery searched
`red bag` and found a $86.24 large red tote, producing a $133.12 basket. That restored
category coverage but was visibly less faithful in proportions; it is not a quality
success.

A second live recovery used observable bag details manually annotated from the
original photo (red, single shoulder strap, small relative to torso). These were
**assistant annotations for the correction-flow evaluation**, not invented model
output or user-confirmed hard constraints. Queries and real responses:

| Query | Total component cap | Raw | Eligible |
|---|---:|---:|---:|
| red shoulder bag | $126.53 | 10 | 10 |
| red small shoulder handbag | $126.53 | 10 | 10 |

The selected listing was “Small Leather Crossbody Shoulder Bag: Red Evening Purse
Handbag Suitable for Evening Parties Shopping and Daily Outings”, $23.99,
AISUM listing `1505_B0FK2L31GV`. The recomputed basket was **$69.87**, preserving the
original **$150** budget and all six required components. This is a basket complete
for the retained inventory, not a claim that every visible item was detected.

The retrieved product image was inspected: burgundy/red, rectangular flap body,
single strap and silver-colored clasp. It is a closer alternative than the large
tote. Exact shade, shape, dimensions, strap length, hardware and identity relative
to the partially obscured reference are not established. Other garment graphics,
fit and jewelry details remain differences/unknowns. Stock, size, shipping, tax and
US delivery are unconfirmed; the total is a listed item subtotal.

These are local coordinator evaluations with cached real image pools and live text
responses, not a newly deployed end-to-end upload benchmark. No production look was
rewritten. Earlier full-photo attempts timed out, exhausted output or failed schema validation.
After making feature keys explicit in the schema and allowing a larger bounded
output, an actual full-photo call returned an accepted tentative inventory. It
identified the bag's red color, single shoulder strap and curved form, described
both wrists as uncertain bands/stacks, and suggested a necklace and hair accessory.
Those extra detections are tentative and can be incorrect. Approximate model wrist
boxes are associated with nearby existing regions one-to-one, preserving all three
provider bracelet components rather than adding two more or merging existing ones.

A third local run combined that actual independent model output, the real saved
image pools and live AISUM recovery. Eight retained components (including the two
tentative extras) had eligible selections at **$62.48**, with no missing slots and
the original $150 budget unchanged. This is inventory coverage, not verified visual
completeness. The bag was **$11.30**, “New Fashion Versatile Textured Shoulder Bag,
Underarm Handbag For Women, Red, Christmas Gift”, AISUM listing
`1555_sg260825182768364744942`.

Its retrieved image was inspected: a red shoulder/underarm bag with prominent white
stripes and a black/white “96” graphic. Those decorations differ from the visible
reference and make it less faithful than the plain flap alternative from the
manually annotated correction run. The model left reference bag pattern unknown;
listing-title evidence did not expose this graphic. **This is a remaining visual
ranking failure, not an exact-match success.** No candidate-image visual reranker
or invented similarity score is claimed. The necklace, clip, jewelry count, garment
fit/graphics, exact bag shape and hardware still need human review.

The third run's queries were `red shoulder bag`,
`thin chain necklace with small pendant`,
`dark hair clip at upper back of head hair accessory`, `blue pants`, two
`gold bracelet` calls, `red small shoulder handbag`, `red underarm bag`, and
`red bag`. Bag responses were respectively 10/10, 10/10, 10/10 and 10/7 raw/eligible
candidates. The bag's residual caps were $126.53 initially and $122.91 on later
queries. Other slots were reconsidered only after initial missing slots had been
searched; all original bracelets remained required.
The active image-search tool schema has no crop/region argument and there is no
verified crop-hosting adapter, so crop-based retrieval is explicitly unavailable.
AISUM remains the only active adapter; retailer links are not new integrations.

## Local verification

From the repository root, with the existing `.env` and Python environment configured:

```sh
.venv/bin/python -m unittest discover -s tests -v
npm --prefix tests/frontend ci --ignore-scripts
npm --prefix tests/frontend test
node --check static/app.js
.venv/bin/python -m compileall -q src scripts tests
.venv/bin/python -m uvicorn src.main:app --reload --port 8000
```

Open http://localhost:8000, sign in normally, open a saved look and use Search again
for a missing component. Expand its quantity/details controls to correct observed
reference details. Tests use fixtures and controlled responses; the live evaluations
above are reported separately. Validation: 100 backend tests and 11 frontend tests passed, plus JavaScript syntax,
Python compilation, fatal-error lint checks and clean diff whitespace. The bounded
beam does not guarantee the global optimum
for large pools. Additional full-upload and human visual evaluation remain necessary.
