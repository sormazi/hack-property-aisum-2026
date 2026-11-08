# Loading UI validation

## Automated checks

```sh
.venv/bin/python -m unittest discover -s tests
npm --prefix tests/frontend test
node --check static/app.js
node --check static/loading.js
uvx ruff check --select E9,F63,F7,F82 src tests scripts
.venv/bin/python -m compileall -q src tests scripts
git diff --check
```

234 backend tests and 33 frontend tests pass. New tests cover whitelisted job snapshots, failure states, photo/photo-free requests, real-response-driven component creation, unknown/missing regions, narrow-region clipping geometry, broken images, deferred corrections, provisional subtotal, retained details, same-job polling deduplication, cross-generation single flight, stale final/create responses, sign-out, network/provider retry, preserved request input and backend-acknowledged versus failed graphic preferences. Existing 15 drawer/Inspiration/frontend checks remain intact. Reduced-motion CSS is tested; a physical screen-reader/reduced-motion device session was not performed.

For normal local operation, follow [setup](setup.md), configure the existing Firebase/Firestore/AISUM dependencies, and run:

```sh
.venv/bin/python -m uvicorn src.main:app --reload --port 8000
```

There is no production fixture switch, new package dependency or image-generation step.

## Browser checks and original-photo acceptance

Chrome was checked at **390 × 844** and **1280 × 900**. At both widths, the measured document width equaled the viewport width; no horizontal page overflow. The original white graphic-shirt/red-bag photo was accessible. Real previously recorded inventory regions were used: pants, shirt and red shoulder bag separately; wrist uncertainty retained; unconfirmed earrings/sunglasses kept outside the required primary sheet in the controlled acceptance setup. Region detail expansion does not require answering a questionnaire.

The screenshots below are **local controlled previews**, explicitly labeled in their fixture bar. Their stages were advanced with visible preview buttons, never production timers. Private recorded inputs and the temporary harness are not shipped. The preview uses isolated in-memory persistence and a fixture identity; no production authentication bypass or preview endpoint was added. A real local `GET /api/looks/{id}` and revision-protected `PATCH /api/looks/{id}` handler were exercised against that isolated store. Saving `red lip print` for the shirt returned an acknowledged priority and it remained present after reopening. This verifies the current API/schema integration, not new retrieval/vision accuracy or production Firebase persistence.

Local uploads were unavailable and local Firestore ADC was absent. No fresh original-photo upload → model search was claimed for the new UI. Previously completed authenticated hosted internet-image journeys verified the existing backend's coarse progression, partial results, saving/reopening and budget/ownership controls, but they predate this UI branch and exposed fidelity failures. The new inventory projection is covered by backend tests and the local recorded-inventory browser check. It requires deployment with this PR before a hosted new-UI acceptance run can be claimed. No merge/deployment was performed for this task.

The saved preview deliberately remains incomplete/unverified; a priority is not proof of visual correctness. No full recreation success, live correction acknowledgement or provisional product stream is fabricated.

## Screenshots

All reference images are from the user's authorized regression photo. Screenshots are for this private repository's UI review, not training or a public dataset.

Mobile reference breakdown (390px):

![Mobile local fixture: actual recorded reference regions](images/loading/loading-mobile-inventory.png)

Desktop reference breakdown (1280px):

![Desktop local fixture: actual recorded reference regions](images/loading/loading-desktop-inventory.png)

Photo-free local fixture:

![Photo-free local fixture](images/loading/loading-mobile-no-photo.png)

Connection interruption retaining the inventory:

![Local interruption fixture](images/loading/loading-mobile-interrupted.png)

Acknowledged graphic preference through the actual local PATCH handler with isolated fixture persistence:

![Local saved priority acknowledgement](images/loading/loading-mobile-priority.png)

## Remaining dependencies

Avinav's backend interface review is needed for the small `loading-v1` read-only projection. Fine-grained provisional product events, a current subtotal during advancing work, in-flight corrections and cancellation remain unsupported as detailed in [the contract](loading-ui-contract.md). This PR ships the reference breakdown and honest progress first. Pairwise comparisons during loading remain deferred; existing saved-result feedback is preserved.
