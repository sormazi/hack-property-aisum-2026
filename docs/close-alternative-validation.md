# Close-alternative evidence and bounded comparison waves: validation record

Base: main `40b3812` (PR #24) plus PR #25 (`20663e7`). Frontend files and frontend tests are byte-identical to main.

## Demonstrated root causes

All of these were found in fresh actual AISUM/model runs, using the original Unsplash references at $150, or in replays of recorded real judgments from `benchmarks/precision-results.json`.

1. **Unknown reference detail treated as a requirement, in three places.**
   - The precision gate required a known reference `graphics` value for tops.
   - The PR #15 plain-top safeguard (`fidelity.check`) separately required a readable reference surface.
   - The model's own top-level verdict flips between MATCH and UNKNOWN when a reference marking is unreadable. The same plain $10 sweatshirt got different verdicts on consecutive runs, while its itemised evidence was the same.
   - Result: the streetwear sweatshirt could never be selected.
2. **Free-text checked attributes not recognised.**
   - The model reports checks such as "Exposed upper-leg fit". The gate only matched exact names like `fit`.
   - Recorded judgments rated MATCH/close with only minor differences were therefore blocked.
   - PR #25 patched this for boots only.
3. **A failed comparison became a dead end.**
   - The sweater's only comparison returned in 15 s but failed envelope validation.
   - The planner then mapped "UNKNOWN after an attempt" to REQUEST_REVIEW, so the sweater never got a recovery search.
4. **Latency is model time per candidate.**
   - Each compared candidate costs roughly 12 to 14 s. Calls took 15 to 65 s depending on gateway load.
   - The first pass compared 14 candidates on 3 model slots, running as two serial waves (103.6 s).

## Changes

- **Unknown is not a requirement.**
  - An unreadable reference marking with an observed plain candidate proceeds to the structure checks.
  - A candidate adding its own marking, or one with an unobserved surface, stays unverified.
  - When the model's UNKNOWN comes only from occluded or unreadable reference detail, with no listed conflict, structural checks observed on both images and a close/partial grade, the gate derives MATCH as `supported_close_alternative_reference_detail_unobservable`.
  - An observed-but-ungraded difference still blocks. CONTRADICTION is never overridden.
- **Severity calibration in the comparison prompt.**
  - Critical: a different garment or construction class, a different neckline family, plain vs graphic, a different dominant color or pattern scheme, a large lightness change within a hue, extreme fit, tactical belt, or a different watch shape.
  - Minor: a closure variant in the same position, a moderate length difference, rib or texture, a slight shade, or sole/strap details.
  - A deterministic backstop rejects clearly light vs clearly dark single-tone colors.
- **Reference observed once per batch.** It is restored into each judgment before the unchanged `PrecisionEvidence` contract validates. The cache version is now v5, and feedback keys for v3/v4 migrate.
- **Checked attributes map to evidence fields on word boundaries.** Both images still need observed values.
- **Robust parsing.**
  - The JSON object is extracted from fenced or prose-wrapped answers.
  - A malformed batch is re-asked once.
  - An internal excerpt is kept for diagnosis.
  - Malformed output is never a pass.
- **Planner recovery.** A component with no usable verdict in its retained pool gets one bounded recovery search. PR #25's two-search plateau still applies.
- **Bounded waves.**
  - Two candidates per component per pass, spread over idle model slots.
  - No new comparison or search wave starts after 100 s of controller time.
  - The look finishes as an honest partial (`search_time_allowance_reached`).

## Fresh actual runs (local backend, real AISUM + gateway, not production)

| Reference | Code | Total | Inventory | Controller | Selected (visually reviewed) | Subtotal |
|---|---|---:|---:|---:|---|---:|
| Sweater | `1f4f614` | 149.8 s | 11.1 s | 138.7 s | Knee-high lace-up platform boot | $58.00 |
| Sweater | `0fbc0f7` | 186.0 s | 44.8 s | 141.2 s | Boot; **navy half-zip wrongly accepted for pale blue** (led to the lightness fix) | $76.59 |
| Streetwear | `76d520a` | 140.3 s | 29.0 s | 111.3 s | Black cargo pants | $46.00 |
| Streetwear | `3d67aa5` | 133.0 s | 25.5 s | 107.5 s | $4 plain heather-grey crewneck; $15.99 black cargo pants | $19.99 |
| Sweater | `3d67aa5` | 161.7 s | 27.0 s | 134.7 s | Knee-high lace-up platform boot | $58.00 |

### Visual review of the final selections

- **Streetwear sweatshirt.** Plain, oversized, dropped-shoulder crewneck with a ribbed hem. It is mid heather grey, while the reference is paler (disclosed). The reference chest mark is unreadable and recorded as unknown.
- **Streetwear pants.** Relaxed black cargo trousers with side cargo pockets. Differences: zip pockets with small printed labels, ankle straps, drawstring waist, and solid black rather than washed charcoal.
- **Sweater boots.** Black knee-high lace-up with a chunky platform, block heel and strap buckles. The shaft strap arrangement differs (disclosed).
- **Missing.**
  - Sweater pieces: the sweater itself (every retrieved candidate had a crew/V neckline, open front, or wrong color), the skirt (purple, red/black, navy, black/white or neutral plaids rather than blue/pink), socks, belt and jewelry.
  - Streetwear pieces: the cap (not reached within the allowance), the backpack (only straps visible) and rings.

### Rejections observed in the fresh runs

- Plaids with a different dominant color scheme.
- Crew/V-neck and open-front cardigans against the mock-collar zip sweater.
- A sage-green sweater.
- A hoodie against a crewneck.
- Plain jeans and dress trousers against cargo pants.
- Boots with different heel and platform construction.
- Athletic shoes against tall boots.
- A shoulder strap and an armpit bag against backpack straps.

Recorded replay (59 real judgments): all 35 contradictions stay rejected. Three gate fixes and three derivations turn previously blocked judgments into disclosed close alternatives.

## Limitations

- End-to-end time is still 2 to 3 minutes. It is dominated by model latency per call, which varied 15 to 65 s for the same request sizes.
- These are a handful of runs. They do not establish general accuracy.
- The lightness fix is verified by tests and replay. A fresh run after it showed no false positive, but the navy candidate was not re-retrieved in that run.
- Save/reopen and hosted authentication were not re-tested against a new deployment. The persistence and auth code is unchanged and covered by the existing suites.
- Product price, variant, stock and delivery are listing claims, not verified purchasing facts.

## Checks

- 288 backend tests pass, 34 frontend tests pass, and `node --check static/app.js` passes.
- `git diff --exit-code origin/main -- static tests/frontend` is clean.
