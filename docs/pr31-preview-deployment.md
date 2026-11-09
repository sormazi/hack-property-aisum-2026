# PR31 experimental preview — 2026-11-09

URL: https://pr31---app-zfebqnj7ya-uc.a.run.app/
Deployed commit a3f0998f8fc79640616028bddaa11a8d93c7bd92; revision app-pr31-a3f0998; image app-pr31:a3f0998. Build54431e71-38a0-4a5d-8e1a-c7010e4555ce succeeded. Revision Ready/Active/ContainerHealthy/ContainerReady/ResourcesAvailable all True.

Config verified from deployed revision: DEPLOYMENT_NAMESPACE=pr31; SEARCH_V2_MODE=on; SEARCH_V2_AUTHORIZED_TEST=1; SEARCH_V2_ENCODER=siglip2; SEARCH_V2_FIRST_PASS_FINALISTS=2; frozen cosine, no custom trained ranker. APP_ORIGIN matches actual tagged URL. CPU2/memory4Gi/concurrency1/revision max-instances1. No paid search smoke trial was run.

Production still receives100% untagged traffic on app-main-bfc148f, SEARCH_V2_MODE=off. Preview tag points to app-pr31-a3f0998 without default traffic. Existing production serving revision/env unchanged. Service template/labels now describe the experimental latest revision; default traffic is explicitly pinned to the existing production revision. This is a supported tagged preview, not a separately provisioned service. Do not move default traffic to latest. Previous traffic was latestRevision=True,100%,revisionName=app-main-bfc148f; rollback serving target is that same revision. No IAM changes or new credentials.

## Smoke checks
Page HTTP200. All nine served static assets byte-for-byte equal to checked-out assets, themselves unchanged from main bfc148f. Unauthenticated /api/me/looks returns401. Google sign-in was attempted and failed auth/unauthorized-domain. Firebase authorizedDomains was independently read through existing authorized Cloud Shell access; neither tagged preview address is listed. Sign-in/save-reopen on the deployed preview are BLOCKED, not passed. No authentication bypass or security-setting modification was made.

Firebase administrator/organizer must authorize exactly pr31---app-zfebqnj7ya-uc.a.run.app in this existing project's Authentication authorized-domain list before users can sign in. Once authorized, reload preview and sign in; searches may be tested manually. Do not use production saved-look URLs expecting preview data to exist. No synthetic private records or actual searches were inserted to claim a smoke-test success.

## Isolation checks
354 backend tests;34 frontend tests; fatal Ruff checks and compileall; diff whitespace check passed. New fixtures verify separate looks/jobs/shares/feedback/upload records even with identical IDs; missing data never falls back; ownership failure remains404; preview worker lease claim cannot find a production job; preview release cannot clear production lease; cleanup cannot reach production upload records or object paths and validates path before metadata mutation; production collection/object defaults remain unchanged. Daily search/upload admission counters intentionally remain shared to prevent extra allowances. Tests use isolated in-memory Firestore fixtures, NOT an emulator or IAM proof. Existing transaction implementation is retained. Full isolation implementation/audit: docs/preview-isolation.md.

One fatal lint issue in the already-existing recorded-pool script was corrected: fetch frozen bytes from the snapshot mapping rather than reference a subsequently deleted closure binding. No experiment was run.

## Quality limitations
No new fidelity claim. Saved V2 held-out runs took143.836s(empty) and214.983s(jeans/boots$41,jacket missing). Plausible jacket reached verification but inconsistent MATCH assertions then repair timeout left it unverified. Top-2 on the earlier single human-labelled pool was promising but not release-ready. Production V2 stays off; PR31 remains experimental/unmerged.

## Access and usage
Existing browser Cloud Shell account deployed the uploaded Git archive; no repository credential was created. Build log reads were denied storage.objects.get, while build status showed SUCCESS and the image deployed normally. No IAM workaround. Runtime secrets were copied privately into a mode-restricted temporary env file and were never printed or committed.

Hourly usage telemetry unavailable: five-hour usage cannot establish the requested hourly cap. Work was limited to isolation, relevant local checks and one preview image build/deployment, without agents, broad search reinvestigation or paid model trials.
