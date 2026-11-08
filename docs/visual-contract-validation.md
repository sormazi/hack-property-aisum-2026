# Image comparison contract validation

Ranking and acceptance policy are unchanged from `36f8dd6`; no full-search experiment was run in this investigation. The frontend remains byte-for-byte unchanged.

## Original failure and evidence limit

The prior 207.23-second streetwear search retained a sweatshirt `ValidationError` at the root (`schema_fields=[""]`). It did not retain the raw response or the Pydantic error subtype/input. The other existing raw-response file is an older empty/truncated completion and cannot explain that failure. Consequently the exact original response defect cannot be identified or reconstructed honestly. A root diagnostic alone does not prove an array, double encoding, invalid JSON, a missing envelope or another particular cause.

A private same-batch reproduction before the patch returned valid output in 59.634 seconds (58.629 seconds in the model request). All four judgments parsed; no candidate was selected. Its sanitized valid response is in `tests/fixtures/actual-sweatshirt-valid-response.json`. It is explicitly **not the unavailable original failing response**. Formatting variants derived from it are labeled synthetic tests. No fabricated original-failure fixture or model reasoning is committed. Private live captures stay outside the repository with restrictive file permissions.

## Demonstrated contract mismatch and changes

The comparison prompt required precision evidence for every candidate and surface evidence for upper garments, but the advertised JSON schema made both optional/nullable. The schema and decoder now require non-null precision on every row and non-null surface on upper garments, with an explicit root judgments envelope and exact supplied candidate IDs. Optional/inapplicable item fields remain optional, with unknown or insufficient defaults rather than invented observations.

The decoder accepts a complete fenced/BOM JSON document, one level of JSON string encoding, an array envelope and a single-row envelope when exactly one candidate is expected. Closed-enum case/whitespace and explicit not-applicable values normalize to their corresponding declared value or unknown; optional nullable fields can stay unavailable. This never manufactures a missing candidate ID, axis, precision object, garment surface or assessment. Extra/duplicate/foreign IDs, incomplete required data, and inconsistent MATCH claims are rejected. Recognizable graphics and construction conflicts are not rewritten.

A component can receive at most one targeted schema-repair model call within its existing session allowance. It uses the same reference region and only invalid/missing candidate images. Valid rows, including valid contradiction judgments, stay unchanged and are not resent. Explicit contradictory MATCH claims or invalid/foreign IDs are hard failures. A failed repair leaves that candidate unverified; a repair timeout preserves the originally valid rows. Network failures do not trigger a schema repair. Existing concurrency, timeout, stale-job checks and total comparison allowance remain intact.

Internal telemetry records request kind, duration, validation status, precise error codes/field paths, formatting normalization paths, validation-failure count, actual repair-call count and recovered-candidate count. It contains no raw response, reasoning or credential values in normal application responses. This fixes error visibility going forward; it does not recover the missing historical response.

## Ordered validation and actual outcome

Recorded actual supported evidence first parsed and selected the $4 gray sweatshirt within the unchanged $150 budget. The parser regression uses its original factual observations and preserves UNKNOWN reference details. This is a recorded-evidence replay, not a fresh search success.

| Live check | Total comparison time | Model request time | Calls | Validation failures | Repairs | Selection |
|---|---:|---:|---:|---|---:|---|
| Original-contract same four-image batch reproduction | 59.634 s | 58.629 s | 1 | 0 | 0 | None; valid conflicts |
| New-contract same four-image batch | 67.669 s | 66.848 s | 1 | No output to validate: ReadTimeout | 0 | None; unverified |
| New-contract exact $4 sweatshirt/reference pair | 31.258 s | 30.404 s | 1 | 0 | 0 | None; assessed contradiction |

The fresh pair returned a schema-valid judgment but reported a critical chest-surface graphic conflict: faint unreadable reference marking versus a plain candidate front, plus a minor off-white/light-warm-gray versus medium-heather-gray shade difference. Existing acceptance logic rejects that judgment. No ranking/policy adjustment was made to override it during this contract task. The reference and listing image were already visually reviewed; the decoder does not infer a new visual judgment.

The live automatic repair path was not exercised because no invalid response was reproduced; its success/failure/timeout/deadline behavior is covered by targeted tests. The exact original failure regression remains blocked by missing raw evidence. A usable fresh comparison selection was not established, so **no full fresh search, merge or deployment was attempted**. No fresh-search latency or complete-basket subtotal is claimed for this code. Production is unchanged by this work.

Run the full backend suite with `.venv/bin/python -m unittest discover -s tests`, frontend suite with `npm --prefix tests/frontend test`, and fatal lint with `uvx ruff check --select E9,F63,F7,F82 src tests scripts`. Existing budget, ownership, persistence and contradiction tests remain required. Verify `git diff --exit-code origin/main -- static tests/frontend` before release.


Final automated checks: **274 backend tests and 34 frontend tests pass**; formatting, fatal Python lint, JavaScript syntax, compilation and whitespace checks pass. Ranking-policy files are unchanged from `36f8dd6`. The requested sanitized original failing-response fixture is unavailable; no synthetic response is represented as that missing evidence.
