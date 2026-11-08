# Outfit looks

Reference outfit photo + total USD budget → a similar complete look using real AISUM
product results. Built with the existing FastAPI, plain HTML/CSS/JavaScript, Firebase
Google authentication, AISUM MCP client, and model gateway.

Create a look, correct or exclude detected categories, lock and replace pieces, mark
pieces already owned, and save/reopen results. Share one selected outfit using a
revocable public view link. Viewers can sign in to make independent personal versions.
Saved or owned pieces can seed a new photo search. Subtotals use integer cents and
exclude unverified taxes and shipping.

## Run

Copy `.env.example` to ignored `.env` and supply the existing team settings. Set up
Google Application Default Credentials for Firestore access, or a local Firestore
emulator. The production service uses its existing runtime identity. Then:

```sh
uv venv --python 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m uvicorn src.main:app --reload --no-access-log
```

Open [localhost:8000](http://localhost:8000). Keep Firebase's existing configuration.
Uploads require server-side `REFERENCE_BUCKET` and `APP_ORIGIN`; otherwise the app
clearly requests a public direct image URL. No team gateway key reaches the browser.

```sh
.venv/bin/python -m unittest discover -s tests -v
node --check static/app.js
.venv/bin/python -m src.budget
```

[Implementation, limits and verification](docs/outfit-implementation.md) ·
[Deployment and rollback](docs/outfit-deploy.md)

The original organizer guides remain in `docs/setup.md`, `docs/deploy.md`,
`docs/claude-code.md`, and `docs/troubleshooting.md`; their diagnostic-card UI examples
refer to the starter, which has been replaced by the outfit workflow. Authentication,
configuration and MCP/gateway clients are retained. Keep this repository private and
all credentials out of commits, screenshots, and logs. Preserve AISUM's user notice.

## Costume and search-quality feature

Optional character confirmation, required costume components, quantities, must-match
attributes and explicit higher-budget suggestions extend the original fashion flow.
Budgets remain unchanged until the user acts; match quality and purchase verification
are reported separately. AISUM remains the only active provider.
See [local usage, API behavior and limitations](docs/costume-search.md) and
[ROADMAP.md](ROADMAP.md). The tests above run offline with fixture providers.

Frontend regression checks (Node >=20.19):

```sh
npm --prefix tests/frontend ci --ignore-scripts
npm --prefix tests/frontend test
```

[Integration validation and access limits](docs/integration-validation.md) ·
[Initial benchmark and review requirements](benchmarks/README.md)

[Reference inventory, missing-piece recovery, and real bag regression evaluation](docs/reference-recovery.md)

[Visual fidelity, explicit feedback, benchmark methods and limitations](docs/visual-fidelity.md)
