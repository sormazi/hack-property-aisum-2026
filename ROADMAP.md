# Outfit search roadmap

Main had no roadmap before this feature. The attached isolated prototype informed
this adaptation; production keeps the existing API, storage, authentication and UI.

Implemented on the search-quality feature branch:

- Versioned costume/fashion components, unknowns, quantities, pairs and explicit
  bundle coverage; deduplicated purchase lines and preserved saved-look flows.
- Confirmed character/version and user must-match attributes; deterministic type and
  identity eligibility before evidence-based ranking.
- Schema-validated query-only planner with literal fallback and backend-owned prices,
  residual budget caps, bounded whole-basket selection and explicit budget consent.
- Separate match and purchase states, missing/deviation reporting, actual found
  optional better baskets, conservative delivered-cost evidence and quote expiry.
- Offline fixture/integration tests and minimal optional component controls.

Future work requiring verified external data:

- Real provider contracts and quote/variant/size/US delivery evidence before enabling
  any additional adapter. AISUM is the only active provider.
- Broader character/version catalog and evaluated visual reranking with attributable
  evidence; no fabricated similarity scores or identity claims.
- Measured recall/performance tuning for the bounded solver and provider searches.
- Verified FX source and freshness policy before supporting non-USD budgets/listings.

See [behavior, local setup, tests and limitations](docs/costume-search.md).
No deployment, merge or model fine-tuning is part of this branch.

Integration follow-up: preserve PR #5 UI, repair drawer save/conflict/feedback handling,
track unknown stock, and disclose pending providers. The initial 20-reference run
failed image downloads and still needs human-reviewed annotations; see benchmarks/README.md.

Reference recovery follow-up (stacked on integration reliability): structured tentative
inventory, bounded recovery of every missing eligible slot, reference-supported query
variants, explicit jewelry review and saved-look retry/correction controls. See
[implementation and real regression evaluation](docs/reference-recovery.md).

Image-comparison follow-up: actual cropped reference/candidate comparisons, ordinal
visual evidence before title/price ranking, private bounded caching/concurrency,
reference-specific resettable feedback and explicit basket choices. See
[measured diagnostic failures and remaining evaluation work](docs/visual-fidelity.md).
Independent human-reviewed everyday/cosplay inventories, held-out visual evaluation
and robust automatic-ranking agreement remain pending; fixture passes are not accuracy.
