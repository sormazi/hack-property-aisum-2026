# Automatic app and PR links

After one-time setup and merging this workflow, push a commit to an open same-repository PR: GitHub Actions runs tests, builds on Google Cloud and updates its `pr-N` tagged URL. Find the clickable URL in the Actions run summary. It stays stable for that PR. Builds take several minutes; a failed test/build leaves the previous version available. Fork PRs run tests only.

Push/merge to main updates the existing app URL after tests and page/auth smoke checks. Closed PRs lose their preview tag. Existing main URL: https://app-248372977740.us-central1.run.app/

The pipeline uses the existing `app` service, runtime identity, secrets and configuration. It deploys with no production traffic, checks the candidate URL, then promotes a specific revision on main. Deployment jobs serialize, avoiding preview/production traffic races. Do not manually deploy to this service concurrently.

## One-time setup in Google Cloud Shell

This requires an account allowed to manage IAM/workload identity in the team's project. Additional coding credits do not grant these permissions. Run the following in Cloud Shell (not inside the app container). If the project disallows any roles/APIs, ask the hackathon cloud administrator; do not switch billing projects.

```bash
PROJECT=aisum-hackathon-foxtrot
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
SA="github-deploy@${PROJECT}.iam.gserviceaccount.com"
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com run.googleapis.com --project "$PROJECT"
gcloud iam service-accounts create github-deploy --project "$PROJECT" --display-name='GitHub deploy'
gcloud iam workload-identity-pools create github --project "$PROJECT" --location global --display-name='GitHub Actions'
gcloud iam workload-identity-pools providers create-oidc github --project "$PROJECT" --location global --workload-identity-pool github --issuer-uri https://token.actions.githubusercontent.com --attribute-mapping='google.subject=assertion.sub,attribute.repository=assertion.repository' --attribute-condition="assertion.repository_id == '1447943594' && assertion.repository_owner_id == '41234537' && (assertion.ref == 'refs/heads/main' || assertion.event_name == 'pull_request')"
gcloud iam service-accounts add-iam-policy-binding "$SA" --project "$PROJECT" --role roles/iam.workloadIdentityUser --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/sormazi/hack-property-aisum-2026"
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role roles/run.sourceDeveloper
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role roles/serviceusage.serviceUsageConsumer
RUNTIME_SA=$(gcloud run services describe app --project "$PROJECT" --region us-central1 --format='value(spec.template.spec.serviceAccountName)')
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_SA" --project "$PROJECT" --member="serviceAccount:$SA" --role roles/iam.serviceAccountUser
# Confirm this is your source-build identity; if source deploy uses a custom
# build account, grant the following role and impersonation on that account instead.
BUILD_SA=$(gcloud builds get-default-service-account --project "$PROJECT" | sed 's|.*/||')
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$BUILD_SA" --role roles/run.builder
gcloud iam service-accounts add-iam-policy-binding "$BUILD_SA" --project "$PROJECT" --member="serviceAccount:$SA" --role roles/iam.serviceAccountUser
printf 'GCP_WIF_PROVIDER=projects/%s/locations/global/workloadIdentityPools/github/providers/github\nGCP_DEPLOY_ACCOUNT=%s\n' "$PROJECT_NUMBER" "$SA"
```

If named resources already exist, inspect/reuse their configuration instead of recreating them. Source deployment roles are documented at https://cloud.google.com/run/docs/deploying-source-code . WIF setup: https://github.com/google-github-actions/auth . No long-lived JSON service-account key is needed.

In GitHub repository Settings → Secrets and variables → Actions → Variables, add the two printed values as `GCP_WIF_PROVIDER` and `GCP_DEPLOY_ACCOUNT`. These identifiers are not API secrets. Repository admins/collaborators who can change deployment workflows are trusted deployers. Do not run untrusted PR code with this identity. No `pull_request_target` execution is used.

Ensure .gcloudignore excludes `gha-creds-*.json`: the authentication action creates this temporary credential file before source builds. No cloud IAM bindings are altered by the workflow itself.

## Preview data and sign-in

Firestore collections use `outfit_pr_N_` for each PR and `outfit_` for production. This is logical separation, not a security boundary: previews use the existing runtime account and shared Firebase project, API credits, reference bucket and infrastructure. Use test uploads/accounts. GCS object names are random; upload metadata is namespaced. Closing a PR removes its URL but does not erase its test Firestore documents or old revisions; clean them up separately after review. Existing bucket lifecycle handles reference-image expiry/deletion.

Every new tagged hostname may need Firebase authorized-domain approval by the AISUM organizers. The public page can pass its smoke check while Google sign-in still fails. Submit the exact preview hostname to the organizers if it is not auto-allowed. Do not assume wildcard authorization. Recheck upload/search/save/share in a signed-in browser before treating a preview as fully verified.

## First activation check

1. Merge this PR after review and set the two variables.
2. In Actions → Test and deploy, run workflow on main. Confirm main URL, existing saved looks, sign-in, upload and search.
3. Open a small test PR based on updated main; check the URL in its successful run summary. Push another commit and confirm it changes at the same URL. Verify preview saves do not appear in production.
4. Close it and confirm the preview tag is removed.

PR branches created before the namespace/workflow change should merge/rebase updated main before using previews. Build costs are Google Cloud charges, distinct from model credits. Preview requests consume shared model/API credits. The present workflow is prepared but cannot be cloud-tested until the WIF/IAM connection exists.
