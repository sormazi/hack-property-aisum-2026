# PR31 focused held-out image review

Reviewed from commit 5c51a9e. No additional paid model trials, searches, agents, acceptance changes, IAM changes or deployment operations. Actual public product images were downloaded for direct review; three image requests timed out. Source references and original private trial evidence remain outside Git.

## Actual visual findings
H1 (143.836s, empty): reference has a loose, tied-front white shirt with fitted dark-blue jeans. The assessed white alternatives have a keyhole neckline or draped/tie neckline rather than the reference's front construction. The shortlisted jeans are visibly lighter and wider/straighter. The inner-top region is too occluded to establish its full garment shape. No usable complete recreation was demonstrated. Earrings timed out. A partial MATCH on lighter wide-leg jeans did not establish a faithful result; no threshold change is justified.

H2 (214.983s, $41): selected dark jeans ($17, 1555_sm251101510251048834) and black boots ($24, 1555_sx260106233815907802763). The reference is dark and low-detail. Jeans broadly correspond to the dark narrow trousers; exact wash and pockets remain uncertain. Boots are visibly shiny with a pronounced tapered/angular toe; the reference footwear looks duller and less pointed. These are approximate pieces, not an exact recreation. The defining olive jacket remains missing.

## Jacket trace
1. Detected component 1, green jacket; retained crop [0.333,0.2866,0.7436,0.667], independent inventory described dark olive hooded long-sleeve outerwear with flap pockets. Low-light reference limits exact construction judgments.
2. Six initial normalized image-search products retained. Recovery later added candidates; second neural pass considered 14. Actual response-field recovery fix is already present and covered by recorded-response tests; this trace contains nonempty recovery results.
3. Initial neural top-2: 1555_sz260916190997487152951 and 1559_210938729. Comparison returned valid schema in55.490s. The former is a dark technical shell with different front-pocket layout and sleeve patch, rather than the reference utility jacket. Its image appears very dark olive/black; the model's exact black-versus-olive claim is uncertain under lighting, but pocket/construction differences are visible. The latter was judged a cropped/padded bomber; its image could not be independently downloaded (timeout), so that judgment is not independently confirmed here.
4. Next top-2: 1555_sm260511103827725858007 and 1555_sm260611203031076680039. The latter is visibly short/boxy olive outerwear with prominent chest patch and snap placket; construction differs from reference. The former is a plausible olive hooded zip-front alternative, though reference length, pocket correspondence and fit cannot be established confidently from the dark reference.
5. Second comparison57.405s returned invalid MATCH assertions for 1555_sm260511103827725858007: inconsistent_match_evidence. Existing single targeted repair then timed out after41.611s. Failed assessment was not promoted. The valid other candidate remained a CONTRADICTION. No second repair or new trial was launched.
6. That plausible candidate was retained AND shortlisted, not dropped before verification. It has no valid completed assessment. No jacket passed eligibility, so none was lost in budget selection. Group ended comparison_unavailable, search_time_allowance_reached. Total visual phases180.009s dominate overall214.983s. This is a demonstrated verification/repair failure plus rejected alternatives, not proof that retrieval found no potentially useful jacket.
7. Other retained images include a dark denim/field jacket without the same hood construction, corduroy jacket, fur-trimmed winter parkas, and camouflage outerwear. None establishes a verified faithful jacket. Some title-only parka candidates were excluded as wrong_component_type; their downloaded images are camouflage and do not demonstrate a lost suitable match. No broad category/ranking change is justified from this case.

No new targeted policy fix: raw invalid response is not retained in these evidence files, so the exact conflicting assertion cannot be reconstructed without inventing evidence. Existing failure code, candidate ID, request duration and failed repair are retained. Do not weaken the inconsistency check to approve the plausible image.

## Isolated preview blocker
No preview URL or revision exists. Reusing existing production configuration on another Cloud Run service would NOT isolate data:
- Store uses firestore.Client(project=FIREBASE_PROJECT_ID), default database; fixed outfit_* collections including looks, jobs and limits.
- Authentication uses that same FIREBASE_PROJECT_ID for token audience/issuer. Changing it merely to redirect persistence also changes sign-in validation.
- No existing configurable test database/collection namespace is supported; photo uploads similarly use shared store records and configured bucket.
- Local gcloud/ADC deployment access is not configured. Previous deployment used browser Cloud Shell; absence of a local CLI alone is not evidence of denied cloud permission.

A separate service with the same config would violate requested isolation even if it could be deployed. No independently provisioned test Firebase project/database configuration was supplied or established here. Creating a new isolation mechanism is beyond this bounded evidence-only session. Firebase authorization for a nonexistent preview domain cannot be tested; do not claim it works. Sign-in and save/reopen preview smoke tests are blocked accordingly. No authentication or IAM bypass was attempted.

Intended experimental config, NOT enabled anywhere by this session: SEARCH_V2_MODE=on, SEARCH_V2_AUTHORIZED_TEST=1, SEARCH_V2_ENCODER=siglip2, SEARCH_V2_FIRST_PASS_FINALISTS=2; frozen cosine, no trained ranker. Neural optional dependencies and adequate memory are also required.

## Checks and status
346 backend and34 frontend tests passed. Existing regression tests cover actual AISUM results envelope and malformed envelope failure, inconsistent MATCH repair, failed assessment remaining unverified, explicit conflicts and unknown occluded details. No tracked frontend differences from production/main baseline bfc148f. No source changes in this session. Production traffic/configuration unchanged; last independently verified revision remains app-main-bfc148f with V2 off (not reverified live this session). No merge or deploy justified by held-out results.

Usage tool reports a300-minute window (14% used at final checkpoint), not hourly consumption. Requested hourly percentage cannot be guaranteed. No paid model trial was started; review reused existing evidence and local tests only. Image HTTP downloads are not model evaluations. Account usage is shared, not task attribution.
