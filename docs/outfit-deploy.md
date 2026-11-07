# Deploy the outfit application

Use the existing project `aisum-hackathon-foxtrot`, Cloud Run service `app`, region
`us-central1`. Keep the existing runtime service account, Firebase settings, secret
values, and public page access. Do not replace all environment variables.

1. Run `.venv/bin/python -m unittest discover -s tests -v` and
   `node --check static/app.js`.
2. Confirm current branch/commit and private repository visibility. Open a reviewable PR.
3. Inspect the current ready revision before deploying. Preserve an existing revision
   for rollback. Build only tracked source; exclude `.env`, `env.yaml`, `.git`, `.venv`,
   caches and all local credentials with `.gcloudignore`.
4. Confirm Firestore read/write and private reference-bucket read/write under the
   runtime identity. If upload access is blocked, leave `REFERENCE_BUCKET` unset and
   clearly expose direct-image-URL input instead. Never make the bucket public.
5. Configure a one-day Delete lifecycle on the private references bucket.
6. Deploy from the reviewed source:

```sh
gcloud run deploy app --source . \
  --project aisum-hackathon-foxtrot --region us-central1 \
  --update-env-vars REFERENCE_BUCKET=aisum-hackathon-foxtrot-outfit-references,APP_ORIGIN=https://app-248372977740.us-central1.run.app \
  --quiet
```

`--update-env-vars` preserves the team's existing configuration and keys. Do not use
`--env-vars-file` from an incomplete local file. Do not add IAM roles or change service
public access as part of a routine redeploy. Cloud Run gets ADC from its service account.

7. Verify `/api/me/looks` is 401 without Firebase authentication. In the browser verify
   sign-in, upload or direct URL, real results, arithmetic, category corrections, lock,
   replace, owned, save/reopen, public sharing, independent copy and mobile layout.
8. Read gateway spend before/after representative completed looks, allowing its reporting
   delay. Report only the observed delta; do not extrapolate per-user costs.

Rollback, if required, uses the previously recorded ready revision:

```sh
gcloud run services update-traffic app --region us-central1 \
  --project aisum-hackathon-foxtrot --to-revisions PREVIOUS_READY_REVISION=100
```
