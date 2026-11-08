# Backend search latency investigation — historical experiment

This records the experiment at `20663e7`, before the scoped acceptance-policy correction. See [reference uncertainty](reference-uncertainty.md) for the subsequent narrow fix and its separate live evaluation. The failed runs below remain historical evidence.

Base: main `40b381268dc5910508c3a2e1e91e7abe9a0f0e2a` (PR #24). The current frontend is unchanged. No traffic was switched to an older revision.

## Chosen approach

A targeted backend fix is reviewable here. A selective rollback was not chosen: the accessible earlier sweater look already lacked the sweater, and its $148.90 basket included visually inappropriate skirt/boot/sock selections. That is not evidence of a demonstrably working search implementation for this reference.

PR #24 serialized components (`max_components=1`) while allowing 180 seconds of image work, 120 of them for retained candidates. It also repeatedly reranked the unassessed tail of growing pools. Raw new IDs counted as progress even when no candidate passed the image gate. Consequently independent comparisons ran in waves and unsuccessful searches often consumed the entire allowance.

A real three-component, two-candidate-batch wave took 107.9 seconds. Restoring bounded four-candidate batches reduced a measured three-component wave to about 54.6–60.9 seconds. These are measured samples with varying live provider/model responses, not a guaranteed latency distribution.

Other demonstrated issues:

- The recovery planner could treat raw type-eligible rows as resolved even after they failed fidelity checks. `REFINE_QUERY` now explicitly marks those targets as requiring recovery.
- Shoe evidence was tested against a garment-oriented list of structural attributes. An actual boot judgment declared shaft length, toe/heel/sole structure and closure, but the gate could not recognize those checked observations. Footwear-specific canonical attributes now count only when both actual-image observations are present. Critical differences, unknown model verdicts and unavailable/uncertain assessment still veto acceptance.
- Model responses repeated explanatory arrays and irrelevant neckline/watch fields for every product. The request schema now omits redundant display prose and inapplicable optional fields. Final evidence still validates through the same `Judgment`/`PrecisionEvidence` contracts; display differences are derived from the model's attributed observations, not invented. Optional unknown values retain their existing unknown/insufficient defaults.

## Changes

- Up to three independent components per comparison cohort, with existing model concurrency capped at three.
- Four candidates per bounded batch, and batched recovery targets/new-candidate comparisons.
- Retained image/candidate/variant cache guards and stale-job checks remain in place.
- Conservative explicit construction-conflict rejection and title-support shortlist ordering. Title support never verifies a visual match or changes eligibility into acceptance.
- No repeated traversal of every unassessed tail before trying a different query: each pass remains a bounded shortlist. Unchecked candidates remain unknown.
- After two distinct searched queries yield no new supported match, preserve the missing component and stop that automatic recovery. A user-requested new search starts a new allowance. Raw IDs alone are not quality improvement.
- Once defining required garments are blocked, minor accessories can still receive source searches, but further image work on them is deferred instead of prolonging an unusable defining basket. Required components remain included/missing; they are not silently removed to claim completeness. Explicitly promoted/must-match pieces retain defining priority.
- No-op comparison cohorts are skipped.
- Image request durations/status/candidate IDs are recorded internally. No model reasoning or credentials are added to normal UI responses.

The existing 65-second per-call ceiling, 180-second comparison ceiling, search allowance, verification requirements, image-capability restrictions, integer-cent budgets, locks/owned costs, quantity/bundle handling, authentication, ownership, persistence and API/frontend contracts remain. No new model/provider was enabled, no credentials/IAM were changed, and no fine-tuning occurred. The gateway exposes only the assigned `deepseek-v4.1-flash`; an experimental request setting did not demonstrate disabled reasoning and was not activated.

## Actual reference evaluation

All runs used the same accessible original reference, not its screenshot:

`https://images.unsplash.com/photo-1793058438539-4d981d7648b7?w=1080&q=80&fm=jpg&fit=max`

Budget: $150. Each listed run made actual AISUM/model calls and measured the full backend image inventory/retrieval/controller path. Earlier intermediate variants are explicitly distinguished. These are local backend end-to-end times, not new production deployment measurements.

| Variant | Actual time | Selected outcome |
|---|---:|---|
| Parallel, two-candidate batches | 233.44 s | No verified selections |
| Four-candidate batches and recovery batching | 221.58 s | No verified selections |
| Footwear mapping and concise-output instruction | 217.86 s | $34 boot alternative; incomplete outfit |
| Concise schema | 236.31 s | $58 boot alternative; incomplete outfit |
| Plateau stopping / bounded tail work | 157.40 s | No verified selections; incomplete outfit |

The last run used 106.16 seconds of image work rather than exhausting 180 seconds. It still took 2 minutes 37 seconds overall and did **not** establish a usable recreation. The earlier production smoke took about 239 seconds, but local/production measurements and stochastic source/model responses are not interchangeable controlled samples.

Actual product images were downloaded and inspected for both boot alternatives. They have the broad black lace-up/platform structure, but shaft, heel and strap/buckle arrangements differ. Neither is verified identical. Price, visible correspondence and the model's MATCH label do not establish variant availability, fit, tax, shipping or US delivery. Those purchasing facts remain unknown. The sweater still was not verified: the inspected blue candidates include crew/slash-neck and button/open-front constructions, or other visible conflicts with the reference's cropped ribbed high-neck zip construction.

The latest run checked twelve sweater candidates and four footwear candidates. Its skirt comparison failed rather than yielding usable evidence. Other pieces remain unresolved; not all retained candidates were visually assessed. We cannot claim that no suitable catalog product exists, or that empty results demonstrate a successful quality fix.

The final cleanup also skips empty comparison calls and avoids treating an open-front title alone as proof that a zipper is absent. Those cleanup changes pass the suites but are not represented as a new successful live visual evaluation.

## Release decision and exact blocker

**Not merged or deployed.** The required evidence for a quicker, consistently useful, visually reviewed result has not passed. Intermediate runs retained a close boot alternative, but the final measured run selected none. A faithful sweater/complete basket was not verified, and the currently exposed provider/model responses do not supply consistent positive evidence. No prior demonstrably working backend for this exact case was found to roll back to safely.

This is an evidence/quality blocker, not a repository or deployment-permission blocker. We did not force a release, weaken a critical-conflict assertion, lower a timeout to disguise the wait, or substitute unrelated products. The existing production release was left untouched.

## Checks

- 255 backend tests pass, including new bounded-concurrency, construction uncertainty, footwear evidence, concise-schema and two-query/no-verified-gain regressions.
- 34 existing frontend tests pass unchanged.
- JavaScript syntax and diff-whitespace checks pass.
- `git diff --exit-code origin/main -- static tests/frontend` confirms frontend source and frontend tests are unchanged.
- Existing auth/ownership, saved/reopened looks, quantities, bundles, locks/owned pieces, explicit budget consent, feedback, swaps, camera, Inspiration and loading race suites remain green.
- No new-build authenticated production smoke or revision verification was claimed: no new build was deployed.

Run from the configured repository:

```sh
.venv/bin/python -m unittest discover -s tests -v
npm --prefix tests/frontend test
node --check static/app.js
git diff --exit-code origin/main -- static tests/frontend
.venv/bin/python -m uvicorn src.main:app --reload --port 8000
```
