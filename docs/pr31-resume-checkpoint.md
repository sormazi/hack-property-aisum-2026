# PR31 checkpoint — 2026-11-09

## Release decision
Do not merge or deploy yet. V2 remains experimental. No test deployment was created. Production was not changed; last verified revision app-main-bfc148f, SEARCH_V2_MODE=off. No frontend changes relative to main bfc148f.

Quota telemetry exposes five-hour (5% used at resume) and weekly windows, not hourly usage. The requested <30% hourly guarantee cannot be established. This resume used existing evidence and local tests only; no additional paid model calls or agents.

## Saved implementation
Prior checkpoint work preserved: unknown occluded reference details remain unknown without overriding explicit conflicts; inconsistent MATCH assertions enter the existing single targeted repair path; comparison cache includes contract version; opt-in model/provider timing and reported-cost accounting. These are not proof of release readiness.

Targeted recovery fix reviewed this resume: AISUM text search returns results, whereas V2 read products and silently discarded actual products. Read and validate results; malformed envelopes produce search_failed. Recorded real responses now recover 19/20 candidates for H1 missing top/pants and 17/20 for H2 glasses/top in approximately 1.35 seconds. Retrieval counts are not fidelity validation.

## Nine-trial approved-product audit
27 candidate opportunities: 10 selected, 6 displaced by another approved sweatshirt, 5 eligibility rejections, 2 model disagreements, 2 basket displacements, 1 not assessed, 1 timeout; no original schema failures. The basket displacements follow existing quality/price rules, not a demonstrated solver bug. Contradictory MATCH assertions and unknown occluded hems are addressed by saved contract tests. Genuine negative judgments remain rejected.

On the identical recorded streetwear pool, neural top-2 selected human-approved defining garments in 5/6 opportunities, both garments in 2/3 runs; baseline 3/6 and 0/3. Mean inclusive recorded-pool latency: 81.9s versus 139.0s. One outfit and three repeats do not establish readiness.

## Completed fresh online trials (saved before this resume)
These use different live candidate pools and are descriptive, not controlled paired retention measurements. Product-image review remains pending. No successful recreation claim is supported.

| Reference | Pipeline | Total seconds | Selected subtotal | Selected components | Model/provider calls |
|---|---|---:|---:|---|---|
| H1 white tied shirt/jeans | baseline |168.407|$26.90|jeans only|8/5|
| H1 |V2|143.836|no basket|none|5/5|
| H2 olive jacket outfit |baseline|181.656|$125.31|jeans, parka, boots|11/6|
| H2 |V2|214.983|$41.00|jeans, boots; jacket missing|9/7|

Visual phase time: H1 baseline132.640s/V2 120.006s; H2 baseline142.611s/V2 180.009s. Verification remains dominant. V2 fewer model calls did not reliably improve latency or garment coverage. H1 empty output is a failure, not a speed improvement.

Gateway-reported model costs: H1 baseline $0.0193258; H2 baseline $0.03205254. V2 partial observed costs H1 $0.010453844 (4/5 responses), H2 $0.021092284 (8/9). Retrieval pricing unavailable; total cost unknown. Per-trial code-version timing around the recovery correction still requires reconciliation before attributing outcomes to that correction.

## Local checks
346 backend tests passed; 34 frontend tests passed; git diff --check passed. Tracked static and tests/frontend files have no differences from main bfc148f. No production smoke test was run because nothing was deployed.

## Next bounded work
Review saved actual online product images and contract outcomes before new paid trials. Reconcile recovery-code version per fresh trial. Add held-out human labels and repeated identical-pool comparisons only with a measurable evaluation budget. Separate authenticated test deployment also needs a supported neural runtime/memory configuration; none is provisioned here. Keep production V2 disabled.
