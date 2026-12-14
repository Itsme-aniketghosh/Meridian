# Deploying Meridian from a fresh project

How to stand up Meridian's phase-3 system on your own Google Cloud project, from a fresh machine, with one script. You type two things: your Google login and the project id. The plan behind it is [PLAN.md](PLAN.md) (§2–3 for the design, §6 for the pass bar this meets).

To see it first, the [deployment video](https://drive.google.com/file/d/1AXIzvESzLH6YW0i2SsXpzvMhq31x1O-w/view) runs every step below on a new project (recorded Dec 6, 2026). What it builds, as one picture: [the whole system](../README.md#figure-1b--the-whole-system).

## What you get

| Piece | What it is | Made by |
|---|---|---|
| The risk endpoint | Cloud Run service `meridian-risk`: `GET /health`, `POST /score`, public, 0–2 instances. It serves the champion model, baked into its image and md5-checked at build and at start | [bootstrap.sh](bootstrap.sh), with [serve/Dockerfile](serve/Dockerfile) |
| The infrastructure | Buckets, the image registry, service accounts, Workload Identity, Secret Manager names, the budget, Cloud Scheduler, the Airflow VM | [infra/terraform](../infra/terraform/README.md) |
| The refresh job | Cloud Run job `meridian-refresh` and its daily trigger (on, 03:00 UTC), on Google's placeholder image until the real one is built | Terraform; its real image is a [next step](#next-steps) |
| Monitoring | Uptime checks on `/health` and the website's `/api/home` from 3 US regions, 6 alerts (down, website down, 5xx, p95 latency, job failed, drift), a dashboard with the SLO and cost panel | [monitoring.tf](../infra/terraform/monitoring.tf), [dashboard.tf](../infra/terraform/dashboard.tf) |
| Slack | Optional: your webhook stored in Secret Manager for the refresh job; Cloud Monitoring's Slack channel is connected in the console | bootstrap.sh, then [by hand](#next-steps) |
| Deploys after the first | [deploy.yml](../.github/workflows/deploy.yml): build, no-traffic revision, smoke test, canary, traffic, rollback, Slack. It runs on the team's project only ([why](#what-a-fresh-project-doesnt-get-yet)) | GitHub Actions |

Every name (service, region, buckets, image repo, accounts) comes from [deploy.toml](deploy.toml) through [deploy_config.py](deploy_config.py). Bucket names carry your project id, so nothing clashes with the team's.

## Before you start

**A Google Cloud project with billing linked.** Create it at console.cloud.google.com/projectcreate and link a billing account. You must own the project, and be able to create budgets on the billing account (Billing Account Administrator or Costs Manager).

**The easy machine is Cloud Shell**: it has `gcloud`, `docker`, `python3`, `curl` and `git`, and you're already signed in. Its own Terraform (`/google/bin/terraform`) is not the pinned version; install the pinned one from [infra/terraform/README.md](../infra/terraform/README.md#run-it) (five lines, into `~/bin`).

**On a laptop** (Linux or macOS; on Windows, use WSL or Cloud Shell), you need:

| Tool | Version | Where the repo says so |
|---|---|---|
| Python | 3.11 or later (3.11 in CI and in the image) | [deploy.yml](../.github/workflows/deploy.yml) `python-version: "3.11"`, [serve/Dockerfile](serve/Dockerfile) `python:3.11-slim`; `deploy_config.py` needs `tomllib` |
| Terraform | 1.7 or later; the README installs **1.16.4** | [main.tf](../infra/terraform/main.tf) `required_version`, which also pins the providers `google ~> 7.0` and `external ~> 2.3` |
| Google Cloud CLI (`gcloud`) | not pinned | |
| Docker | not pinned; 23 or later, for BuildKit (the build reads `serve/Dockerfile.dockerignore`) | the refresh job's run log used Docker 29.9.2 |
| `curl` | any | |
| `gh` (GitHub CLI) | not pinned; **not needed** by bootstrap.sh | only to run `deploy.yml` by hand on the team's project |

bootstrap.sh checks each of these first and stops with a clear message if one is missing or too old.

## The one command

```bash
git clone https://github.com/Itsme-aniketghosh/Meridian && cd Meridian
Model-Deployment/bootstrap.sh <your-project-id>
```

Leave out the project id and it asks. `--dry-run` prints every command it would run and runs none (it only reads the repo). Re-running is safe: it skips what's done.

Four optional settings, from the environment:

| Variable | Default | What for |
|---|---|---|
| `ALERT_EMAILS` | your gcloud account | who gets the budget and service alerts (comma-separated, at most 5) |
| `MERIDIAN_SLACK_WEBHOOK` | unset: no Slack | stored once in Secret Manager as `MERIDIAN_SLACK_WEBHOOK`; never printed or written to disk |
| `SLACK_CHANNEL` | empty | the display name of a Slack channel you connected in Cloud Monitoring's console ([Next steps](#next-steps)): every alert pages it |
| `REDEPLOY=1` | off | build and deploy even when the champion already serves, e.g. to bake in a new `history.pkl` |

## What it does, in order

1. **Checks the tools**: Python ≥ 3.11, Terraform ≥ 1.7, Docker ≥ 23 with its daemon running, `gcloud`, `curl`.
2. **Reads the project id** (argument, `PROJECT_ID`, or a prompt). It refuses the team's own project: that one is run from [infra/terraform/README.md](../infra/terraform/README.md) and deployed by `deploy.yml`.
3. **Signs in, only if needed**: `gcloud auth login` when no account is active, `gcloud auth application-default login` when Terraform has no credentials.
4. **Checks the project and its billing**: stops with a link if billing isn't enabled, before anything is created. It reads the billing account id from there, so you don't type it.
5. **Enables** `serviceusage` and `cloudresourcemanager`, which Terraform needs before it can enable the rest.
6. **Makes Terraform's state bucket** `<project>-tfstate` (private, versioned), unless it's there.
7. **Writes Terraform's inputs** to `infra/terraform/bootstrap-<project>.tfvars.json`, which git ignores: the billing account, the alert emails and `SLACK_CHANNEL`, and empty lists for the team-only `refresh_developers` and `airflow_users`, so a team member's `terraform.tfvars` never leaks into your project.
8. **`terraform init -reconfigure`** on your project's state bucket. Never `-migrate-state`, which would copy another project's state.
9. **`terraform apply`** with `-var project_id=<project>`. Nothing is imported on a fresh project ([imports.tf](../infra/terraform/imports.tf)), and the team guard ([guard.tf](../infra/terraform/guard.tf)) stands aside.
10. **Stores the Slack webhook**, if you gave one and the secret has no value yet.
11. **Gets the champion**: `champion.py --source committed` reads `Model-Pipeline/registry/` and checks the model file's md5, as `deploy.yml` does off main. A fresh project's registry has no champion pointer to read. Then it makes a `.venv` with [serve/requirements.txt](serve/requirements.txt), which [smoke.py](smoke.py) needs to score the smoke commit itself.
12. **Checks what serves**: if `/health` already names this champion's version and md5, it skips to step 17.
13. **Fetches `history.pkl`** from `gs://<project>-meridian-cache/history/latest.pkl` (deploy.toml `[serve_history]`). A fresh project has none until the refresh job runs, so the image scores known commits only.
14. **Builds and pushes the image**: `docker build --platform linux/amd64 -f Model-Deployment/serve/Dockerfile --build-arg MODEL_VERSION=… --build-arg MODEL_MD5=…`, the same build args as `deploy.yml`, then `docker push` to `us-east1-docker.pkg.dev/<project>/meridian-images/risk:<version>`.
15. **Deploys a revision with no traffic**, tagged `c-<version>`, as `deploy.yml` does, and runs `smoke.py` against its tag URL. A failure stops here: the revision keeps 0%.
16. **Moves all traffic to it** (`gcloud run services update-traffic --to-revisions <revision>=100`).
17. **Smoke-tests the service's own URL**, then prints the URL, a `curl` to try, the dashboard link and the next steps.

### Why it deploys instead of running deploy.yml

`deploy.yml` signs in through Workload Identity with the project number and repository written in `deploy.toml` (`[gcp]`, `[github]`), so it can reach only the team's project. bootstrap.sh runs the same steps from your own login: build, no-traffic revision, smoke test at the tag URL, traffic, smoke test at the service URL ([traffic.py](traffic.py) reads the revisions, as in `deploy.yml`). Two steps differ, both because the revision serving before is Terraform's placeholder, which can't score anything:
- there is **no canary**: it would split traffic with the placeholder;
- **traffic moves without `history.pkl`**: `deploy.yml` refuses that, but known commits scoring beats nothing scoring.

## What you type

- Your Google login, in a browser, only if you aren't signed in (Cloud Shell already is).
- The project id.
- Optionally, the Slack webhook (`MERIDIAN_SLACK_WEBHOOK=...`) and the alert emails.
- `yes`, only when you tear it down.

Nothing else: the billing account comes from the project, and every name comes from `deploy.toml`.

## Check it worked

```bash
URL=$(terraform -chdir=infra/terraform output -raw risk_url)
curl -s "$URL/health"
# {"ok": true, "model": {"version": "85b4684ae33697e771ba4defa5cc4cb5618bcd6a", "md5": "2a0c9cc656b43fc4e471c70223c4b4ca"}}

curl -s -X POST "$URL/score" -H 'Content-Type: application/json' \
     -d '{"repo": "apache/spark", "sha": "3d819389819557523f373c192f88a594b665734d"}'
# {"risk": …, "percentile_val": …, "p9": {"rule": …, "alert": …},
#  "model": {"version": "85b4684…", "md5": "2a0c9cc6…"}, "features_version": "…"}
```

The `sha` is deploy.toml `[smoke] sha`, a validation commit. [smoke.py](smoke.py) checks the same call: `/health` names the champion, and `/score`'s risk equals the champion's own score for that commit to 1e-9. Run it again any time:

```bash
.venv/bin/python Model-Deployment/smoke.py --url "$URL" \
  --version 85b4684ae33697e771ba4defa5cc4cb5618bcd6a --md5 2a0c9cc656b43fc4e471c70223c4b4ca
```

(The version and md5 are the committed `Model-Pipeline/registry/champion.json`'s; bootstrap.sh prints them.)

`terraform -chdir=infra/terraform output dashboard_url` opens the dashboard. Its cost tiles show data once the service has answered some scores.

## Next steps

**Scoring new pushes (`history.pkl`).** Until the refresh job has run once, `/score` scores known commits and refuses a push's numstat ("this server has no base block history"). To get it, build the job's image, point the job at it and run it; the commands are the README's "The job, by hand", with your project:

```bash
P=<your-project-id>; R=us-east1
IMG=$(python3 Model-Deployment/deploy_config.py --project $P --get derived.images.refresh):$(git rev-parse --short=12 HEAD)
docker build --platform linux/amd64 -f Model-Deployment/refresh/Dockerfile --build-arg GIT_SHA=$(git rev-parse HEAD) -t "$IMG" .
docker push "$IMG"
gcloud run jobs update meridian-refresh --image "$IMG" --region $R --project $P \
  --update-secrets MERIDIAN_SLACK_WEBHOOK=MERIDIAN_SLACK_WEBHOOK:latest   # only if you stored a webhook
gcloud run jobs execute meridian-refresh --region $R --project $P --wait
REDEPLOY=1 Model-Deployment/bootstrap.sh $P   # bakes the new history.pkl into the image
```

The first run is cold: about 66 minutes (cloning Spark and pulling ~62,000 Jira tickets, then SZZ on every fix commit; [refresh/RUN-LOG.md](refresh/RUN-LOG.md) §12). Later runs take about 5 minutes. Use `--update-env-vars`/`--update-secrets`, never `--set-env-vars`, which drops `MERIDIAN_DEPLOY_PROJECT`.

**The daily schedule** is on (`[schedule] paused = false`): Cloud Scheduler starts the job every night at 03:00 UTC, and a warm run with the real image costs about 2 cents. To keep it off, set `paused = true` in `deploy.toml` and run bootstrap.sh again.

**Slack for the alerts.** Google connects Slack to Cloud Monitoring only in the console: Monitoring → Alerting → Edit notification channels → Slack → Add new, then give it a display name. Then `SLACK_CHANNEL="<that display name>" Model-Deployment/bootstrap.sh <your-project-id>`, and every alert pages it. Keep setting it on later runs: without it, the apply takes Slack off the alerts.

**The Airflow VM** is created and starts on its daily window, but won't start Airflow until two passwords are in Secret Manager ([README, Airflow](../infra/terraform/README.md#airflow-the-hosted-pipeline)).

## Costs

From [infra/terraform/README.md](../infra/terraform/README.md#cost):
- **Idle costs about $0** for the endpoint: it's billed only while a request runs, scales to zero, and the uptime check's calls are within the free tier. The buckets start empty, and a secret with no value isn't billed.
- **Alerts, the uptime check, the dashboard, the SLOs and the log-based metrics: $0.**
- **The Airflow VM is the one thing billed while idle**: about $12 a month (~$0.40 a day: compute for ~4 hours a day, its disks, snapshots and Cloud NAT). Tear down when you're done.
- **The refresh job**, every night: about 2 cents a warm run at Cloud Run jobs' list price (2 vCPU and 8 GiB; the team's nightly runs took 6–11 minutes), and about 20 cents for the cold first run (~66 minutes).
- **A budget** of $25 alerts at 50, 90 and 100%, counted before credits.

## Tear it down

```bash
Model-Deployment/bootstrap.sh <your-project-id> --destroy
```

It runs `terraform destroy` on your project's own state, and Terraform asks before deleting anything (type `yes`). The guard doesn't apply on a fresh project. Left behind on purpose: the state bucket, the enabled APIs, and the `meridian-models` repository (Terraform abandons it rather than delete model versions). To remove everything, billing included:

```bash
gcloud projects delete <your-project-id>
```

A deleted project's Workload Identity pool keeps its id for 30 days: to rebuild in the same project within that time, see [Troubleshooting](#troubleshooting).

## Troubleshooting

Failures the repo has met, and what fixed them. Rows marked *not seen yet* are what a fresh project is likely to hit, not something on record.

| You see | Why | Fix |
|---|---|---|
| the first apply fails at the Airflow VM after about 20 minutes | the VM was made near 06:00 UTC and its own schedule (`window_stop`) stopped it before it ran (Dec 3) | none: bootstrap.sh applies once more by itself, and the second apply goes through in a few minutes |
| `terraform isn't installed`, or `terraform -version` isn't 1.16.4, in Cloud Shell | Cloud Shell's own Terraform (`/google/bin/terraform`) isn't the pinned version, or is missing | the pinned install in [infra/terraform/README.md](../infra/terraform/README.md#run-it) |
| `apply` fails on `google_cloud_run_v2_service_iam_member.public` | your organization blocks `allUsers` (domain-restricted sharing) | set `invoker_iam_disabled = true` on the service in [run.tf](../infra/terraform/run.tf) and remove that resource ([README](../infra/terraform/README.md#if-the-public-access-is-refused)), or use a project outside the organization |
| `apply` fails on the Workload Identity pool after a teardown | a deleted pool keeps its id for 30 days | a new project, or `gcloud iam workload-identity-pools undelete github --location=global --project <id>` and import it ([README](../infra/terraform/README.md#a-fresh-project)) |
| `this checkout's Terraform state is gs://…, but the run is for …` | Terraform was initialised on another project's state ([deploy_config.py](deploy_config.py) stops it before it plans) | run bootstrap.sh again: it always runs `init -reconfigure` on your project's bucket |
| `apply` fails on `google_billing_budget.project` (403), *not seen yet* | your login can't create budgets on the billing account | ask its administrator for Billing Account Costs Manager, or use a billing account you administer |
| an `apply` error right after the APIs are enabled, *not seen yet* | Google is still turning an API on | run bootstrap.sh again; the apply picks up where it stopped |
| `smoke: /health serves … md5 …, deploy.yml checked …` or `gave risk …, the champion gives …` | the image isn't the champion, or its scorer is wrong (the planted `wrong-risk` test fails here: 0.4871 against 0.4947) | the new revision has no traffic and the old one serves; check the build log and `Model-Pipeline/registry/` |
| `/score` on a push: "this server has no base block history" | the image was built without `history.pkl` | [Next steps](#next-steps): run the refresh job once, then `REDEPLOY=1` |
| the refresh job's first run times out or is killed | a cold run takes ~66 min and ~3.3 GB of files in memory; 1 h and 4Gi were too little ([RUN-LOG](refresh/RUN-LOG.md) §11–12) | already fixed in deploy.toml: 2 h, 8Gi. Don't cancel a cold run; the next runs take ~5 min |
| the job loses `MERIDIAN_DEPLOY_PROJECT` and writes to the wrong buckets | `gcloud run jobs update --set-env-vars` replaces all variables, and Terraform doesn't restore it | `--update-env-vars` and `--update-secrets` only ([README](../infra/terraform/README.md#for-deployyml-and-the-images)) |
| "Unable to open the Slack app" in the console | the browser blocks the Slack pop-up | allow pop-ups for console.cloud.google.com |
| the image won't start on Cloud Run after building on an Apple silicon laptop, *not seen yet* | an arm64 image (the job's image was pushed as `linux/amd64`, RUN-LOG §11) | bootstrap.sh builds `--platform linux/amd64`; do the same by hand |
| `deploy.yml` can't sign in for your project | Workload Identity trusts deploy.toml's `[github] repository` main branch, and the workflow names the team's project number | expected: on a fresh project, deploy with bootstrap.sh ([below](#what-a-fresh-project-doesnt-get-yet)) |

## What a fresh project doesn't get yet

What the repo doesn't do on a fresh project, as of this script:
1. **No automatic redeploys.** `deploy.yml` (on `model.yml` success or a D3 dispatch) reaches only the team's project: it reads `[gcp] project` and `project_number` and signs in through `[github] repository`. On your project, redeploys are `REDEPLOY=1 bootstrap.sh`.
2. **Your project's Workload Identity trusts the team repository's `main`** (`[github] repository`), as the team's does. A fork that wants its own CI must change `[github]` (and `[gcp]`) in `deploy.toml`.
3. **No `history.pkl` until the refresh job runs**, and bootstrap.sh doesn't build or deploy the job's image ([Next steps](#next-steps)). Until then `/score` takes known commits only.
4. **The champion is the committed one.** A fresh `meridian-models` has no champion pointer, and `model.yml` pushes only to the team's registry.
5. **The Airflow VM has no off switch.** Terraform always makes it (~$12 a month), and it needs two passwords by hand before Airflow starts.
6. **The budget's dates are fixed** to Nov 17 – Dec 31, 2026 (`[budget]`), and there's no switch to leave it out. A run after Dec 31 asks for a budget over a past period; that hasn't been tried.
7. **Slack for the alerts is console-only**, and the job reads the webhook only once its image is deployed with `--update-secrets`.
8. **Run once on a real fresh project** (Dec 3, by a teammate who didn't build it). The first apply stopped at the Airflow VM and a second went through ([Troubleshooting](#troubleshooting)), so bootstrap.sh now applies twice by itself. It's also checked by `bash -n`, shellcheck, and a `--dry-run` with stubbed tools ([tests/test_bootstrap.py](tests/test_bootstrap.py)).
