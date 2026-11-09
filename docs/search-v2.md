# Search V2: experimental backend, disabled by default

V2 is a reviewable implementation, **not an approved production replacement**.
Current frontend assets are unchanged. No model weights or private images/events
are committed. No live-user training or new retailer integration is enabled.

## Audit and rollout

Work starts from main `1b2bd15` (PRs #25–29 merged; no open PRs at audit).
Cloud Run was inspected on November 9, 2026: `app-main-3d2d660` serves 100% of
traffic. Its container has 1 CPU and 512 MiB RAM. Main and production differ.
No traffic or configuration was changed in this task.

Main also recognizes one demo reference by perceptual hash and substitutes fixed
listings. That is not general retrieval evidence. The explicit benchmark commands
and V2 jobs bypass that demo shortcut. Legacy/off behavior is preserved.

An inherited contract bug was found: the prompt requests a shared `reference`,
but the merged parser discarded it rather than restoring it into each candidate's
PrecisionEvidence. The parser now restores only the supplied shared observation;
conflicting shared/per-row observations are rejected. Missing surface fields still
fail. Tests for shared reference/repair had incomplete surface fixtures and assumed
batching independent of concurrency; fixtures now supply required fields and the
repair test explicitly uses one model slot. Assertions were not relaxed to accept
failed assessments. Invalid responses still get at most one targeted repair.

## Execution

1. Existing image-capable inventory and AISUM image retrieval run concurrently.
   Inventory, crops, unknowns and separate layers persist through the request.
2. V2 adds a bounded text wave for components with no usable retrieval candidates:
   at most eight attempts, two concurrent, first query for each target before second
   queries, with required/prominent pieces first. AISUM is unchanged. No hosted crop
   adapter or undocumented crop-search capability is claimed.
3. Central V2 policy wraps the existing audited category/identity, precision and
   surface rules. Ranking, basket eligibility and recovery consume that decision.
   Missing metadata remains unknown; invalid listings and explicit contradictions
   are excluded. Owned/locked pieces and photo-free requests retain existing rules.
4. A pinned frozen encoder batches the reference crop and candidate images. Sparse
   structured correspondence and cosine features feed an optional pairwise ranker.
   MMR creates a diverse small finalist set (currently two, provisional). Scores
   are internal ordering values, not calibrated match probabilities or verification.
5. Existing image-capable final assessment validates these finalists, isolates the
   actual garment and supplies category-specific evidence. Unassessed products stay
   unverified. Supported close alternatives disclose differences and uncertainty.
6. The integer-cent basket solver retains quantities, bundles, locks, owned items,
   residual budgets and explicit budget consent. Missing pieces remain missing.
7. Existing bounded controller recovery preserves valid choices, stops after two
   rounds without supported evidence gain, and retains explicit error/stop reasons.
   Initial V2 queries share the controller's attempted-query set/call allowance.
   Current scoped assessments are not repeatedly embedded as new evidence.

V2 intentionally reuses the controller/visual parser rather than forking authentication,
persistence or API response contracts. The current API delivers the final look only;
loading stages are not fake progressive verified products. Time to first delivered
useful result is therefore completion latency. Early progressive cards need future
frontend work and are not implemented here.

## Encoders and operational setup

Both pinned models are Apache-2.0 per their upstream cards:
- [Google SigLIP 2 base 224](https://huggingface.co/google/siglip2-base-patch16-224)
- [Marqo FashionSigLIP](https://huggingface.co/Marqo/marqo-fashionSigLIP)

`encoder.SPECS` pins immutable revisions. SigLIP 2 uses the Transformers vision
model; FashionSigLIP loads only the vision trunk using safetensors into timm.
No remote Python model code or pickle objects are executed. RGB/bicubic squash,
224 pixels, mean/std .5 are versioned. Both encoders remain frozen.

```bash
uv pip install --python .venv/bin/python -r requirements-neural.txt
.venv/bin/python scripts/prepare_neural.py siglip2
.venv/bin/python scripts/prepare_neural.py fashion
```

Downloads are an explicit operator step. Runtime loads local pinned files only.
Optional neural dependencies do not change the normal web deployment requirements.

Feature flags (backend only):
- `SEARCH_V2_MODE=off` (default): legacy pipeline.
- `SEARCH_V2_MODE=shadow`, `SEARCH_V2_AUTHORIZED_TEST=1`: encoder scores recorded on
  an authorized test worker; legacy ordering, eligibility and paid comparisons kept.
- `SEARCH_V2_MODE=on`, `SEARCH_V2_AUTHORIZED_TEST=1`: experimental shortlist/policy.
- `SEARCH_V2_ENCODER=siglip2|fashion`: provisional test choice, not a proven winner.

Never enable on general traffic on these results. Use a separate test worker with
sufficient memory; the local two-model benchmark peaked around 1.5 GiB, above the
current production container's memory. Cold weight downloading/loading is outside
the warm inference number. Cloud CPU latency and actual hosting cost remain
unmeasured. Extra compute/dependency cost is real; fewer model calls alone does not
establish lower cost per useful result. Provider billing data is unavailable.

Both public-product and private-reference embedding/download caches are request-local,
separate, bounded and erased on exit. No persistent image cache is authorized here.
Keys include content, crop, encoder revision, preprocessing and policy. Candidate
crops require explicit verified-detector provenance. Without such crops, listing
models' other clothes can influence embedding ordering; this remains a limitation,
not a reason to skip finalist verification.

## Evaluation and training

See `benchmarks/v2/README.md` and `docs/search-v2-results.md` for actual outcomes.
Two regression references were visually inspected by the assistant; they are not
human-reviewed ground truth or a held-out benchmark. The annotation schema supports
30–50 outfits, permissions, crops, uncertainty, defining pieces and split leakage
checks. That larger reviewed dataset still needs authorized images/human labels.

```bash
.venv/bin/python scripts/benchmark_neural.py --pool LOCAL_POOL.json \
  --reference LOCAL_REFERENCE.jpg --output LOCAL_NEURAL_REPORT.json
.venv/bin/python scripts/benchmark_search_v2.py --reference-url AUTHORIZED_URL \
  --mode shadow --budget 150 --pool LOCAL_POOL.json --output LOCAL_SHADOW.json
.venv/bin/python scripts/benchmark_search_v2.py --reference-url AUTHORIZED_URL \
  --mode on --budget 150 --output LOCAL_FRESH_REPORT.json
.venv/bin/python scripts/train_ranker.py LOCAL_TRAIN.json LOCAL_TEST.json \
  LOCAL_MODEL.json --encoder 'PINNED_ENCODER_VERSION'
```

Ranker data consists of explicit reviewed preferred/other correspondence vectors,
reference IDs, product families, permission provenance and signal type. Reference
and product-family overlap across train/test is rejected. A small tanh MLP learns
pairwise logistic loss offline with fixed seed, feature/dataset/weight versions.
Synthetic plumbing tests do not establish real quality. No legitimate reviewed
training corpus is available; no trained model is enabled. Loading requires an
independent validation report, compatible encoder/features and an operator-pinned
SHA-256 (`SEARCH_V2_RANKER_PATH`, `SEARCH_V2_RANKER_SHA256`). JSON numeric arrays only.
Personal taste is not a fidelity feature. No per-click shared-weight updates exist.

## Feedback foundation and privacy

Existing feedback and patch endpoints are reused; no frontend files or duplicate
feedback API were added. The server records response-delivery order, reference and
candidate versions, revision, timestamp and explicit correction/swap events inside
an owner-protected, bounded private ledger. Stale/foreign IDs fail. Repeated delivery
and event keys deduplicate. Public sharing and normal API projections omit the ledger.

An API response is delivery evidence, **not proof a card was actually seen**. The
current frontend does not report viewport impressions, store clicks or dwell.
Those signals remain deferred. Never generate unseen negatives. Rename is recorded
as rename/ambiguous interest, not a visual-accuracy label. A swap persists through
the existing save transaction; this is reference-specific preference evidence, not
an independent human fidelity judgment. Saves are not match ground truth.

`training_enabled=false` and per-event `training_eligible=false` are unconditional.
Provider/hackathon permission for training on live activity is not established; no
private event/image export or live activity training is implemented. Explicit-pair
training currently accepts only separately authorized/licensed or synthetic inputs.

Future UI contracts, if authorized later: a revision-bound impression token listing
actually visible candidate IDs/positions; explicit optional store-click/save intent;
reference-specific corrected attributes. These require ownership/version/delivery
validation and do not imply training consent.

Deferred retention hooks: opt-in closer-match/price-drop/restock alerts, saved fit,
size/budget preferences and owned-piece reuse. No notifications, artificial scarcity,
ratings/popularity fabrication, dark patterns or frontend changes were added.

Jobs pin their backend mode at claim time. Reverting the flag routes new work to
legacy, preserving the contract for work already in flight; no history reset or old
full-app traffic switch is needed. Finalist evidence, not embeddings, remains the
purchase eligibility authority in both modes.
