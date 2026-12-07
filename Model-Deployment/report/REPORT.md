# Meridian: Model Deployment Report

**Phase 3: Model Deployment** · Submission date: December 7, 2026 · Status as of the expo freeze, December 4, 2026 (tag `expo-freeze-2026-12-04`). The code freeze is tag `freeze-dec3` (December 3); #234 and #235 merged after it.

| | |
|---|---|
| Project | Meridian: unified intelligence for retiring internal APIs (code, git and Jira joined into one dated map) |
| Model deployed | Defect-risk model: a random forest that scores a push for review priority (phase 2 champion) |
| Repository | `Itsme-aniketghosh/Meridian`, branch `main` |
| Deployment target | Cloud: Google Cloud Platform, region `us-east1` |
| Serving service | Cloud Run service `meridian-risk` (`GET /health`, `POST /score`) |
| Product service | Cloud Run service `meridian-views` (the Meridian website, which calls the model) |
| Automation | Terraform (infrastructure), GitHub Actions (build, test, deploy, canary, rollback), Cloud Run job + Cloud Scheduler (nightly refresh, monitoring, retraining) |
| Monitoring | Cloud Logging and Cloud Monitoring (uptime checks, 6 alert policies, SLOs, one product dashboard), Slack notifications |
| Replication | One script: [`Model-Deployment/bootstrap.sh`](../bootstrap.sh), documented in [`Model-Deployment/DEPLOY.md`](../DEPLOY.md) |
| Video | **Pending** (§7) |

**How to read this report.** Every claim points to the test, run, log line, figure, file or pull request that shows it; `#N` is a pull request in the repository. The pass bars were written before the runs (Appendix A), and anything not yet tested or done is listed as such (Appendix G).

Sections §1–§8 follow the order of the course's *Model Deployment Submission Guidelines*. The appendices hold the supporting evidence: pass bars, latency, cost, incidents and limitations.

---

## Contents

1. [Overview](#1-overview)
2. [Cloud vs. Edge Deployment](#2-cloud-vs-edge-deployment)
3. [Cloud Deployment on GCP](#3-cloud-deployment-on-gcp)
   1. [Deployment Service](#31-deployment-service)
   2. [Deployment Automation](#32-deployment-automation)
   3. [Connection to Repository](#33-connection-to-repository)
   4. [Detailed Steps for Replication](#34-detailed-steps-for-replication)
4. [Edge Deployment](#4-edge-deployment)
5. [Model Monitoring and Triggering Retraining](#5-model-monitoring-and-triggering-retraining)
   1. [Monitoring for Model Decay and Data Shift](#51-monitoring-for-model-decay-and-data-shift)
   2. [Detecting Data Shift](#52-detecting-data-shift)
   3. [Threshold for Triggering Retraining](#53-threshold-for-triggering-retraining)
   4. [Automating the Retraining Pipeline](#54-automating-the-retraining-pipeline)
   5. [Notifications for Model Retraining](#55-notifications-for-model-retraining)
6. [Code Submission](#6-code-submission)
7. [Video Submission](#7-video-submission)
8. [Evaluation Criteria: Self-Assessment](#8-evaluation-criteria-self-assessment)
- Appendices: [A. Pass bars](#appendix-a-pass-bars-written-before-the-runs) · [B. Integration tests](#appendix-b-integration-tests-on-cloud-run-t1t5) · [C. Latency and speed](#appendix-c-latency-cold-start-and-speed) · [D. Cost](#appendix-d-cost) · [E. Interface contracts](#appendix-e-interface-contracts-d1d5) · [F. What broke and how it was fixed](#appendix-f-what-broke-and-how-it-was-fixed) · [G. Limitations and open items](#appendix-g-limitations-and-open-items) · [H. Sources](#appendix-h-sources)

---

## 1. Overview

- Phases 1 (data pipeline) and 2 (defect-risk model and product) ran locally or in GitHub Actions; their only cloud pieces were the model registry (a store of versioned models) and the keyless sign-in GitHub Actions uses to push to it (Workload Identity Federation).
- Phase 3 deploys the model to Google Cloud behind a public HTTPS endpoint, with no manual deployment steps.
- It monitors the input data, the model's accuracy and the service, and can refit the model when the data moves. The retrain switch is off in git until the team turns it on (§5.4).

**The model.**

- The phase 2 champion (the model approved to serve): a scikit-learn random forest that ranks pushes to Apache Spark by the risk that they introduce a bug.
- Validation (2023) PR-AUC is 0.4067, against a base rate of about 0.12. (PR-AUC = area under the precision-recall curve; random ranking scores about the base rate, the share of buggy pushes.)
- Version `85b4684ae33697e771ba4defa5cc4cb5618bcd6a`, `model.joblib` md5 (a file checksum) `2a0c9cc656b43fc4e471c70223c4b4ca` ([phase 2 report §2](../../Model-Pipeline/report/REPORT.md)).
- On the held-out 2024 test year it beats the lines × files baseline by a paired +0.054 PR-AUC [+0.028, +0.081].

**What was deployed:**

- Model endpoint: `meridian-risk`, a Cloud Run service. The champion and its precomputed history are baked into the image; md5s checked at build and again at start.
- Terraform (infrastructure written as code) builds the project from `deploy.toml`, the one file that holds every name, threshold, schedule and budget, apart from the names of the log-based metrics, SLOs and dashboard, which are in the `.tf` files.
- `deploy.yml` deploys with no manual steps:
  1. pulls the champion from the model registry and checks its md5;
  2. builds the image and smoke-tests it on the runner (smoke test = a quick check that answers are right);
  3. deploys a revision (a numbered version of the service) with no traffic and smoke-tests that revision;
  4. runs a 10% canary (the new revision gets 10% of real traffic first) for 3 minutes;
  5. moves traffic to 100% and smoke-tests the service again.
  
  Any failure rolls back to the revision that served before.
- `meridian-refresh`, a Cloud Run job started nightly by Cloud Scheduler: pulls new Spark commits and Jira tickets, rebuilds the data block, checks data drift (inputs changing) and model decay (accuracy falling). Threshold crossed with the switch on: refit, then the promotion gate (the refit must beat the champion). Switch off, as now: it logs "retrain due, switch off".
- Promotion: `model.yml` on `main` re-runs the gate and the bias checks, then pushes to the registry. `deploy.yml` deploys automatically when `model.yml` succeeds.
- Cloud Monitoring: uptime checks (scheduled outside calls), six alert policies, two SLOs (service-level objectives, targets the service must meet), a cost panel; alerts go to Slack.
- The Meridian website (`meridian-views`) uses the live model on its *Check a push* page, with its own deploy workflow (`views.yml`), smoke test, rollback and uptime check.

### Results summary

Terms: p95 = 95% of calls were faster; cold start = a new instance's time to first answer; PSI = a number for how much a feature's data has shifted; planted image = broken on purpose to test the checks; signed rules = the thresholds signed off after validation.

| Area | Result | Evidence |
|---|---|---|
| Endpoint correctness | 20 validation commits scored as pushes against `p9.py`: max difference 0.0; scored by SHA against the judged score: 1.1e-16 (bar 1e-9) | #148 |
| Privacy (no names) | 1,000 scored commits, every response and log line checked against 9,896 emails, 8,378 person ids and 9,102 name words: 0 hits | [`reports/serve_no_names.json`](../reports/serve_no_names.json), #159 |
| Latency on Cloud Run | p95 **333 ms** over 200 warm calls, 0 errors (bar 2 s); cold start **10.0 s** and **14.4 s** (bar 15 s) | [`reports/serve_latency.json`](../reports/serve_latency.json), #170, #175 |
| Bad image never serves | Live on `main`, Nov 28: a planted wrong-score image stopped at the revision's smoke test with **0% traffic**; a planted slow image failed the canary (p95 **2,660 ms** > 2 s) and **rolled back in 5 s**; a normal run passed the canary (p95 231 ms, 0 errors over 360 calls) and went to 100% | [`reports/live_session/RUN-LOG.md`](../reports/live_session/RUN-LOG.md), #181, #183 |
| Real data drift | 2025–26 against train: PSI **0.33** on `prior_bug_fixes`; last 30 days against 2024 (signed rule): PSI **0.347** on `la`; nightly refresh Nov 28: PSI **0.4616** on `la` | [`monitor/RESULTS.md`](../monitor/RESULTS.md), [`refresh/RUN-LOG.md`](../refresh/RUN-LOG.md) §16 |
| Thresholds validated | The rules as first written false-alarmed on 7 of 12, 11 of 12 and 2 of 4 validation windows; the signed rules fire on 0 of 12 validation months and 0 of 2 validation half-years | [`monitor/RESULTS.md`](../monitor/RESULTS.md) §4–7, #146, #176 |
| Retraining loop | On Cloud Run: drift → refit → gate in **7 m 57 s**; a refit that is not better is refused and the champion is kept (gate exit 3); `deploy.yml` starts **3 s** after `model.yml`; no refit has beaten the champion yet, so a better model has never been deployed (Appendix G) | [`refresh/RUN-LOG.md`](../refresh/RUN-LOG.md) §15, #179 |
| Notifications | Posted to Slack for real: deploy stopped, canary failed and rolled back, new model deployed, drift found; a real "retraining triggered" post is still open (Appendix G) | §5.5, [`figures/`](figures/) |
| Replication | `bootstrap.sh` on a fresh project, run on Dec 3 by a teammate who did not build it: `/score` gave the champion's risk in about 28 min, then the project was torn down (§3.4.4) | #229 |
| Cost | Integration tests about **$0.10**; monitoring $0; budget of $25 with alerts at 50/90/100%; actual phase spend pending | Appendix D |

### Architecture

```mermaid
flowchart LR
  gh["GitHub: main"] -->|"model.yml: train, gate, bias, registry push"| reg[("Artifact Registry<br/>meridian-models<br/>champion")]
  gh -->|"model.yml green (workflow_run)"| dep["deploy.yml"]
  reg --> dep
  dep -->|"build, smoke test on runner, no-traffic revision,<br/>smoke test, canary 10% for 3 min, 100%, smoke test"| risk["Cloud Run<br/>meridian-risk<br/>GET /health · POST /score"]
  dep -.->|"any failure after the move"| rb["rollback to the<br/>revision before"]
  site["Cloud Run<br/>meridian-views<br/>the website"] -->|"Check a push (CORS)"| risk
  caller["a push / curl"] --> risk
  risk --> logs[("Cloud Logging<br/>one JSON line per call")]
  sched["Cloud Scheduler<br/>nightly 03:00 UTC"] --> job["Cloud Run job<br/>meridian-refresh"]
  job -->|"new Spark commits + Jira"| blk[("GCS: data block, private")]
  job -->|"history.pkl"| cache[("GCS: cache")]
  cache -->|"baked into the image"| dep
  job -->|"drift + decay report"| mon[("GCS: monitor reports")]
  job -->|"retrain due"| refit["refit → promotion gate"]
  logs --> cm["Cloud Monitoring<br/>uptime, 6 alerts, SLOs, dashboard"]
  cm --> slack["Slack #meridian-alerts"]
  dep --> slack
  job --> slack
```

CORS = the browser rule that lets the website call the model's address.

---

## 2. Cloud vs. Edge Deployment

**Meridian is deployed to the cloud:** Google Cloud Platform, region `us-east1`.

- Deployment service: Cloud Run, a managed, container-based serverless platform (Google runs and scales our container), used as a service (the endpoint) and as a job (refresh and retraining).

**Why cloud and not edge** (edge = running the model on the user's own device):

- The model scores a push using the repository's whole commit history: about 7.6 MB of precomputed per-author and per-file state.
- The callers are CI and the Meridian website.
- No device, no offline use, no constrained hardware: edge would add cost and nothing else ([PLAN §2](../PLAN.md)). §4 therefore does not apply.

**Services used:**

| GCP service | What runs on it | Why it was chosen |
|---|---|---|
| **Cloud Run service** `meridian-risk` | The model endpoint | Runs our container as it is, scales to zero (no calls, no running instance: idle costs $0), HTTPS and load balancing included. The model is a 5 MB scikit-learn forest that needs no GPU |
| **Cloud Run service** `meridian-views` | The Meridian website, which calls the endpoint | Same platform, same deploy pattern |
| **Cloud Run job** `meridian-refresh` + **Cloud Scheduler** | Nightly data refresh, drift and decay checks, retraining | A job is billed only while it runs |
| **Artifact Registry** | `meridian-models` (the model registry, from phase 2) and `meridian-images` (container images) | It already held the champion |
| **Cloud Storage** | Data block, monitoring reports, caches: private buckets, public access prevented | The block holds real names and is never public |
| **Cloud Logging and Cloud Monitoring** | Structured logs, uptime checks, alerts, SLOs, dashboard | Built in, $0 at our volume |
| **Secret Manager** | Slack webhook, the refresh job's GitHub token (`repository_dispatch`, D3), Airflow passwords | No secrets in git or in images |
| **Compute Engine** VM `meridian-airflow` | Phase 1's Airflow (the scheduler that runs the data pipeline), for the full product pipeline and the weekly rebuild, on a daily ~4 h window | Approved Nov 25 (#172); applied Nov 27 (#191); runs 01:45–06:00 UTC daily |
| **IAM + Workload Identity Federation** | GitHub Actions signs in without keys (it shows a short-lived token instead), from this repository's `main` only | The university blocks service-account keys |
| **GitHub Actions** | CI, build, deploy, canary, rollback | Where CI already ran |
| **Terraform** | All of the above GCP resources; a person adds the secrets' values and connects Slack, once each (§3.2) | Deployment is not a manual process |

**Alternatives considered and rejected** ([PLAN §2](../PLAN.md)):

| Option | Why not |
|---|---|
| Vertex AI endpoint | Always on, about $70+ a month, for a 5 MB model |
| GKE (Kubernetes) | A cluster to run one container; Cloud Run gives the same revisions, traffic splitting and autoscaling without managing nodes |
| Cloud Functions | Cloud Run already runs our container unchanged, and Functions would need the model repackaged |
| Cloud Composer | $300–400 a month; the refresh is a single Cloud Run job, and Airflow runs on a windowed VM |

---

## 3. Cloud Deployment on GCP

### 3.1 Deployment Service

- **Service:** Cloud Run (fully managed; runs a container as a web service). It covers the pods, services, load balancing, versioning and triggers of the guidelines' examples (GKE, Cloud Functions, Vertex AI).
- Terms: revision = one deployed version; canary = new revision gets a small share of real traffic first; CORS = which websites may call the API; preflight = the browser's check before a call.

| Guideline concept | How it is configured on Cloud Run | Where |
|---|---|---|
| Container / pod | One container per instance from `Model-Deployment/serve/Dockerfile` (`python:3.11-slim`, non-root): **1 vCPU, 1 GiB**, **concurrency 20** requests per instance, **30 s** request timeout | `deploy.toml [services.risk]`, [`infra/terraform/run.tf`](../../infra/terraform/run.tf) |
| Replicas / autoscaling | **0 to 2 instances**; scales to zero when idle. `[warm] instances` is 0 in git; for the expo it is set to 1 from the evening of Dec 7 to 2 PM on Dec 8 (then 0 again), which keeps one instance warm at the service level | `deploy.toml [services.risk]`, `[warm]` (#202) |
| Service / load balancing | Google's front end terminates HTTPS, redirects http → https, and balances requests across instances and across revisions by traffic percentage | Cloud Run |
| Versioning | Every deploy is a new **revision** tagged `c-<model version>` (planted test images get `p-…`), so any revision can be addressed by its tag URL and rolled back to by name | `deploy.yml`, [`traffic.py`](../traffic.py) |
| Traffic management | New revision at 0% → smoke test → **10% canary for 180 s** → 100% → smoke test; rollback moves 100% back to the previous revision | `deploy.toml [canary]`, [`canary.py`](../canary.py) |
| Trigger | HTTPS requests (public, unauthenticated; no personal data goes out, so cost is the only thing to protect) | `run.tf` |
| Access control | CORS for the website's origins only; any other origin's preflight is refused with 403 | `serve/app.py`, `MERIDIAN_CORS_ORIGINS` set by `deploy.yml` |
| Request limits | Body cap 256 KB (413 above it); negative `Content-Length` refused (400) | `serve/app.py`, `deploy.toml max_request_kb` (kept equal by a test) |

**The endpoint (contract D1).** `Model-Deployment/serve/` uses only the Python standard library for its HTTP server ([PLAN §4](../PLAN.md)):

```
GET  /health -> 200 {"ok": true, "model": {"version", "md5"}}
POST /score  {"repo": "apache/spark", "sha": "<a commit in the block>"}
             {"repo": "apache/spark", "numstat": [[added, deleted, "path"], ...], "subject": "...", "author_email_hash": "<sha256>"}
          -> 200 {"risk", "percentile_val", "p9": {"rule", "alert"}, "model": {"version", "md5"}, "features_version"}
             400 bad body · 413 over the size cap · 422 a repository the model wasn't trained on
```

Design choices that keep serving correct:

- Same feature code: pushes go through `p9.push_features`, which built the training features, so serving cannot drift (#140).
- History precomputed: replaying Spark's history took 1.88 s (bar: 2 s). The refresh job now writes `history.pkl` (7.6 MB, keyed by email hash, no email in it); `deploy.yml` bakes it in. A push now scores in 21 ms inside the image (#148, #149).
- Model checked (md5 = file fingerprint): `serve/buildcheck.py` refuses to build unless the model is the version and md5 `deploy.yml` checked; the service refuses to start if the feature table's md5 is not the champion's `features_md5` (#143, #148); `/health` reports the version and md5 serving.

### 3.2 Deployment Automation

- Fully scripted: Terraform (infrastructure as code) and GitHub Actions (GitHub's job runner). One console step, done once with #171: connecting Slack to Cloud Monitoring, which Google offers only in the console; Terraform then finds that channel by name. Each secret's value is added once by a person, so none is in git or in Terraform's state.

#### Infrastructure: Terraform ([`infra/terraform/`](../../infra/terraform/README.md))

- Files: `apis.tf`, `iam.tf`, `wif.tf`, `registry.tf`, `storage.tf`, `secrets.tf`, `run.tf`, `views.tf`, `scheduler.tf`, `monitoring.tf`, `dashboard.tf` (log-based metrics, SLOs = service targets), `product.tf` (dashboard), `budget.tf`, `airflow.tf`, `guard.tf`, `imports.tf`, plus `main.tf`, `variables.tf` and `outputs.tf`.
- Names: from `deploy.toml` via [`deploy_config.py`](../deploy_config.py), apart from the log-based metrics', SLOs' and dashboard's, which are in the `.tf` files; `tests/test_deploy_config.py` fails on a hard-coded `deploy.toml` name in a `.tf` file or workflow, or if phase 2's `model.toml` and `model.yml` disagree with `deploy.toml`.
- Applied Nov 19 on the team project: 4 imported (phase 2's registry, CI account, Workload Identity pool and provider), 46 added, 1 changed, 0 destroyed. A plan (Terraform's dry run) right after: no changes (#138).
- Dec 5, after #240 was applied: a full plan from `main` (`cdd83e5`) against the live project printed "No changes. Your infrastructure matches the configuration." ([`refresh/RUN-LOG.md`](../refresh/RUN-LOG.md) §19).
- Least privilege: one service account per job, granted only on its resource, apart from two project-wide roles: the refresh job's metric writer, which Google grants only per project, and Vertex AI user on `meridian-ci`, granted outside Terraform. Deploy reads only `history/` in the cache bucket, never the data block (#153, #155); the serving container reads no bucket (all in its image).
- Guard check: stops a run on the team project before it deletes CI's sign-in, the registry or a bucket (#161). An `apply -target` skips it, as the [Terraform README](../../infra/terraform/README.md) warns.

#### Model deployment: [`.github/workflows/deploy.yml`](../../.github/workflows/deploy.yml)

- Champion pointer = the Artifact Registry record naming the model that should serve.

| Guideline requirement | How `deploy.yml` does it | Script |
|---|---|---|
| **Pull the latest model from the registry** | Reads the registry's champion pointer in Artifact Registry (`meridian-models`), downloads the model and checks its md5 against the record; a mismatch stops the run | [`champion.py`](../champion.py) |
| **Deploy or update the model** | Builds the image (buildx, Actions layer cache), pushes it to `meridian-images`, deploys a new revision at 0% traffic, smoke-tests it, runs the canary, moves 100%, smoke-tests the service. If the champion already serves, the run ends green with nothing built | `deploy.yml`, [`smoke.py`](../smoke.py), [`canary.py`](../canary.py), [`traffic.py`](../traffic.py) |
| **Monitor and log the deployment status** | Each step writes to the run's summary (image, revision, timings, canary error rate and p95, traffic split, rollback); a structured `deploy` log line goes to Cloud Logging; Slack gets the outcome; the product dashboard draws scores per hour by model version as stacked bars, so a canary of a new model version shows both versions | `deploy.yml`, [`notify.py`](../notify.py), [`infra/terraform/product.tf`](../../infra/terraform/product.tf) |

**Pipeline steps and their stop conditions** (smoke test = a quick check of a correct answer; p95 = 95% of calls are faster):

| Step | Runs on | Stops the deploy when |
|---|---|---|
| Champion from the registry pointer, md5 checked | every run | the md5 is not the record's |
| Build the image | every run | the build check finds the wrong champion |
| Smoke test on the runner | every run (except a planted `wrong-risk` on `main`, below) | `/health` does not name the champion, or `/score` for the smoke commit differs from the **model pipeline's own score** by more than 1e-9 |
| Push; deploy a revision with **0% traffic**, tag `c-<sha>` | `main` | |
| Smoke test the revision through its tag URL | `main` | same checks; traffic never moves |
| **Canary: 10% for 180 s**, about 360 calls | `main` | error rate > 1%, p95 > 2 s, the split never reaching the new model, or a reply from an unknown model (#181) |
| 100%, then smoke test the service URL | `main` | |
| **Rollback** | `main` | any failure after traffic moves: 100% back to the previous revision, by name, then checked (#157, #181) |

- The smoke test compares with the model pipeline, not `serve/`'s code; before #157, a scorer bug would have agreed with itself and passed.

**Proven with planted broken images** (#158, #183):

- The manual `plant` input breaks `serve/scorer.py` in the run's checkout only; planted images get own tags, so the champion's image and `c-` tag never move.
- For `wrong-risk` on `main`, the runner's own smoke test is skipped, so the broken image reaches Cloud Run and the check that runs only on `main` (the revision's smoke test) is the one shown stopping it.

| Run (Nov 28, `main`) | Planted fault | Outcome |
|---|---|---|
| 46192113243 | `wrong-risk`: one feature read as 0 | Stopped at the revision's smoke test (risk 0.48709 vs 0.49469); **0% traffic**; Slack "deploy stopped" |
| 46192460510 | `slow`: 2.5 s per score | Passed both smoke tests, **failed the canary** on p95 (2,660 ms > 2 s), **rolled back in 5 s**; Slack "canary failed, rolled back" |
| 46192931699 | none | Canary passed (p95 231 ms, 0 errors over 360 calls), revision `00009-rog` at 100%; Slack "new model deployed" |

- During all three runs, `/health` answered with the champion on 82 of 82 samples ([`reports/live_session/RUN-LOG.md`](../reports/live_session/RUN-LOG.md)).
- Earlier, a PR dry run (Nov 25, run 45541785353) stopped the wrong-score image on the runner; nothing was pushed.

**The website follows the same pattern** ([`views.yml`](../../.github/workflows/views.yml), #198):

- Build `meridian-views` → smoke test on the runner (fixture data) → revision with no traffic → smoke test (`views_smoke.py`: `/api/home` gives the expected block, site loads, no email in either) → 100%; rollback on failure.
- At the expo freeze (tag `expo-freeze-2026-12-04`, which includes #234), `meridian-views-00037-jar` serves 100%, with `00035-niq` kept for rollback.

### 3.3 Connection to Repository

- GitHub Actions signs in to GCP by Workload Identity Federation (no stored key), trusting this repository's `main` branch only (`infra/terraform/wif.tf`).
- Terms: `workflow_run` = starts when another workflow ends; `repository_dispatch` = starts from an API call.

| Trigger | Workflow | What it does |
|---|---|---|
| Push to `main` touching `Model-Pipeline/**` | `model.yml` | Trains (refit with committed parameters, or the full search on request), runs the promotion gate and bias checks, pushes a promoted model to the registry and moves the champion pointer |
| **`model.yml` completes successfully on `main`** (`workflow_run`) | `deploy.yml` | Deploys the new champion automatically (§3.2). Measured: `deploy.yml` started **3 s** after `model.yml` finished (T5, Appendix B) |
| `repository_dispatch` `champion-updated` (contract D3) | `deploy.yml` | Deploys a champion named in the payload; refused unless it matches the registry pointer (#173) |
| Pull request touching deploy code | `deploy.yml` | Dry run: build, smoke test on the runner, nothing pushed |
| Manual (`workflow_dispatch`) | `deploy.yml`, `views.yml` | Deploy on demand; `plant` input for the broken-image tests |
| Push to `main` or PR touching `infra/**`, `deploy.toml` or other deploy config | `infra.yml` | `terraform fmt`/`validate`, config tests |
| Every PR, and every push to `main` | `ci.yml` | The test suites, sharded |
| An issue opened from the website's *Retire an API* | `retire.yml` | Opens a config PR for a teammate to approve: it adds the API to the pipeline's tracked list (`meridian.toml`) and its replacement and removal date to `retirements.toml`, the plan the website shows. For an API already tracked, only the plan changes (#234). Nobody edits the config by hand |

**Operational note.**

- Since the Nov 28 live session, `deploy.yml` is `disabled_manually` except during planned, supervised deploys ([`reports/live_session/RUN-LOG.md`](../reports/live_session/RUN-LOG.md); [`refresh/RUN-LOG.md`](../refresh/RUN-LOG.md) §17, step 8).
- Why: no unplanned merge changes the model between code freeze (Dec 3) and expo (Dec 8). Triggers unchanged; re-enabling restores them.

### 3.4 Detailed Steps for Replication

Full guide, with troubleshooting: [`Model-Deployment/DEPLOY.md`](../DEPLOY.md). Summary below.

#### 3.4.1 Environment setup

**Prerequisites:**

- A Google Cloud project with billing linked.
- Project owner, plus budget rights on the billing account (Billing Account Administrator or Billing Account Costs Manager). Terraform creates every other role and service account.
- Easiest: Google Cloud Shell (browser terminal), with `gcloud`, `docker`, `python3`, `curl` and `git`, signed in. Since June 20, 2026 it lacks Terraform: install the pinned, checksummed 1.16.4 from [`infra/terraform/README.md`](../../infra/terraform/README.md#run-it) (five lines, into `~/bin`).

**On a laptop** (Linux or macOS; on Windows use WSL or Cloud Shell):

| Tool | Version |
|---|---|
| Python | ≥ 3.11 (`tomllib`; 3.11 in CI and in the image) |
| Terraform | ≥ 1.7 (pinned 1.16.4; providers `google ~> 7.0`, `external ~> 2.3`) |
| Google Cloud CLI | any recent |
| Docker | ≥ 23 (BuildKit), daemon running |
| curl, git | any |

- Python dependencies pinned in [`serve/requirements.txt`](../serve/requirements.txt) (serving), [`refresh/requirements.txt`](../refresh/requirements.txt) (refresh job), root [`requirements.txt`](../../requirements.txt).
- `bootstrap.sh` checks every tool first; it stops with a clear message if one is missing or too old.

#### 3.4.2 Running the deployment script

1. Clone and run, with your project id:

```bash
git clone https://github.com/Itsme-aniketghosh/Meridian && cd Meridian
Model-Deployment/bootstrap.sh <your-project-id>
```

2. Type your Google login (if not signed in) and the project id. `--dry-run` prints every command without running it; re-running skips completed steps. Optional settings: `ALERT_EMAILS`, `MERIDIAN_SLACK_WEBHOOK` (stored once in Secret Manager, never printed), `SLACK_CHANNEL`, `REDEPLOY=1`.

**What the script does, in order:**

1. Checks tools and versions.
2. Reads the project id; refuses the team's own project.
3. Signs in only if needed (`gcloud auth login`, `gcloud auth application-default login`).
4. Checks billing is enabled before creating anything; reads the billing account from the project.
5. Enables `serviceusage` and `cloudresourcemanager`.
6. Creates Terraform's state bucket `<project>-tfstate` (private, versioned; state = Terraform's record of what exists).
7. Writes Terraform's inputs to a git-ignored `bootstrap-<project>.tfvars.json`.
8. Runs `terraform init -reconfigure` on that bucket.
9. Runs `terraform apply`; if it fails, applies once more, since a fresh project's first apply can stop at the Airflow VM (#229).
10. Stores the Slack webhook, if given.
11. Takes the committed champion (`champion.py --source committed`); checks its md5.
12. Skips to step 17 if `/health` already names this champion.
13. Fetches `history.pkl` from the cache bucket, if any.
14. Builds (`--platform linux/amd64`) and pushes the image.
15. Deploys a revision with **no traffic**, tagged `c-<version>`; smoke-tests its tag URL.
16. Moves 100% of traffic to it.
17. Smoke-tests the service URL; prints the URL, a `curl` to try and the dashboard link.

3. You should see step 17's output: URL, `curl`, dashboard link.

- No canary on a fresh project: the previous revision is Terraform's placeholder, nothing to split traffic with. Otherwise the same steps as `deploy.yml`, from your own login.
- Later deploys: `REDEPLOY=1 bootstrap.sh`, or `deploy.yml` on the team project.
- **Tear down:** `Model-Deployment/bootstrap.sh <project-id> --destroy` runs `terraform destroy`, which asks first. The model registry is abandoned, not deleted, so model versions survive.

#### 3.4.3 Verifying the deployment

1. Call both endpoints. You should see the outputs in the comments.

```bash
URL=$(terraform -chdir=infra/terraform output -raw risk_url)

curl -s "$URL/health"
# {"ok": true, "model": {"version": "85b4684ae33697e771ba4defa5cc4cb5618bcd6a", "md5": "2a0c9cc656b43fc4e471c70223c4b4ca"}}

curl -s -X POST "$URL/score" -H 'Content-Type: application/json' \
     -d '{"repo": "apache/spark", "sha": "3d819389819557523f373c192f88a594b665734d"}'
# risk 0.4946872061692944: the smoke commit's judged score (deploy.toml [smoke], #148)
```

2. Run the automated check (compares with the model pipeline's own score to 1e-9):

```bash
.venv/bin/python Model-Deployment/smoke.py --url "$URL" \
  --version 85b4684ae33697e771ba4defa5cc4cb5618bcd6a --md5 2a0c9cc656b43fc4e471c70223c4b4ca
```

3. Open the monitoring dashboard: `terraform -chdir=infra/terraform output dashboard_url`.

4. Optional, **to score new pushes** (not only known commits): run the refresh job once for `history.pkl`, then `REDEPLOY=1 bootstrap.sh` (DEPLOY.md, "Next steps"). Cold first run about 66 minutes; later runs about 5–8 minutes.

#### 3.4.4 Replication record

| Check | Result |
|---|---|
| Script static checks | `bash -n`, shellcheck, and a `--dry-run` with stubbed tools in [`tests/test_bootstrap.py`](../tests/test_bootstrap.py) |
| Fresh project, by a teammate who did not build it (Dec 3) | The first `terraform apply` stopped at the Airflow VM: the VM was created at 06:01 UTC and its own instance schedule (`window_stop` 06:00 UTC) stopped it 24 s later. A second apply went through in 4 min. Fix merged the same day: `bootstrap.sh` applies once more by itself, and DEPLOY.md's troubleshooting lists the cause (#229) |
| `/health` and `/score` on the fresh project | **Passed.** Step 15, the revision's tag URL: `/health` 0.066 s, `/score` 0.189 s, risk 0.4946872061692944. Step 17, the service URL: `/health` 0.061 s, `/score` 0.097 s, risk 0.4946872061692943 against the champion's 0.4946872061692944 (within 1e-9). Model `85b4684ae336`, md5 `2a0c9cc6…`. About 28.5 min in all (24 m 12 s for the first try, 4 m 12 s for the re-run) |
| Manual steps noted by the tester | Beyond the login and the project id: creating the project and linking billing in the console, and installing Terraform in Cloud Shell. Both are prerequisites in §3.4.1; the script checks each and stops with a pointer, having created nothing. The re-run after the Airflow VM stop is now automatic (#229). A fresh project has no `history.pkl`, so it scores known commits only, as the script says |
| Teardown | `bootstrap.sh --destroy` on 101 resources: the first try stopped after 53 on a Cloud Shell network error (IPv6 "cannot assign requested address" to Google's APIs), not a Meridian fault; a second run destroyed the other 48. The project was then deleted (`gcloud projects delete`). It ran on a separate trial account, not the team's project, for a few cents |

---

## 4. Edge Deployment

**Not applicable: Meridian is deployed to the cloud only** (§2). Each item of the guideline's §4 is answered below for completeness.

| Guideline item | Status |
|---|---|
| 4.1 Model optimization (quantization, pruning, distillation) | Not applicable. The model is a 5 MB random forest that serves a push in 21 ms on 1 vCPU; the optimization that mattered was moving history replay out of the request (1.88 s → 21 ms, §3.1) |
| 4.2 Edge platform (TFLite, ONNX, Jetson) | Not applicable |
| 4.3 Pushing the model to edge devices | Not applicable; the cloud equivalent is §3.2–3.3 |
| 4.4 Replication on edge devices | Not applicable; the cloud equivalent is §3.4 |

---

## 5. Model Monitoring and Triggering Retraining

**Label latency shapes the design.** Label latency is the wait before a commit's true label is known.

- A commit counts as bug-inducing only once a later fix is traced back to it. This can take up to 365 days.
- So accuracy-type metrics on fresh traffic are not available in real time.

Meridian therefore monitors three layers:

1. Data drift (new inputs look different from the data the model learned from): the early signal, computed on every nightly refresh.
2. Model decay (the model's quality drops over time): measured only on windows whose labels have settled.
3. Service health: measured continuously in Cloud Monitoring.

### 5.1 Monitoring for Model Decay and Data Shift

**Performance metric.**

- Decay metric: PR-AUC (how well the model ranks risky commits above safe ones). Chosen because the data is imbalanced (positive rate 6–13%) and the model is used as a ranking.
- Decision metric: the paired bootstrap difference against the lines × files baseline. The bootstrap resamples the same commits many times and compares the model with this simple size baseline on each resample. It is needed because PR-AUC on its own falls whenever the base rate (the share of bug-inducing commits) falls.
- Precision, recall and F1 at the alert threshold: reported by the phase 2 pipeline.
- The model never fires alerts on its own: it cannot reach the 0.80 precision bar ([phase 2 report §10](../../Model-Pipeline/report/REPORT.md)).
- Code: [`monitor/decay.py`](../monitor/decay.py), [`monitor/report.py`](../monitor/report.py).

**Decay on settled windows** ([`monitor/RESULTS.md`](../monitor/RESULTS.md) §6, 1,000 bootstrap reps):

| Half-year | Positives | Positive rate | PR-AUC | Model − lines × files [95% CI] |
|---|---|---|---|---|
| 2023H1 | 255 | 13.1% | 0.439 | +0.104 [+0.063, +0.141] |
| 2023H2 | 231 | 10.7% | 0.380 | +0.068 [+0.029, +0.102] |
| 2025H1 | 103 | 6.5% | 0.213 | +0.032 [**−0.016**, +0.083] |

- The signed run uses `model.toml`'s 2,000 reps at seed 1. It gives [−0.010, +0.079] for 2025H1.
- 2025's PR-AUC is low mostly because the base rate halved. The lines × files baseline falls the same way, 0.309 → 0.168.
- The paired comparison shows that the model's edge over the baseline is no longer clear of zero. This is a decay signal.

**Service and operational monitoring** (Cloud Monitoring, [`infra/terraform/monitoring.tf`](../../infra/terraform/monitoring.tf), [`dashboard.tf`](../../infra/terraform/dashboard.tf), [`product.tf`](../../infra/terraform/product.tf), applied Nov 24 and Dec 2–3; #160, #171, #206, #211, #219):

- Uptime checks (a probe that calls a URL and expects an answer) on `/health` and on the website's `/api/home`, from 3 US regions every 5 minutes. That is about 52,000 checks a month, of 1 million free.
- Six alert policies:
  - `/health` failing from 2+ regions;
  - the website failing from 2+ regions;
  - 5xx (server errors) above 1% over 10 minutes;
  - p95 latency (the time 95% of requests stay under) above 2 s over 10 minutes;
  - a refresh execution failing;
  - drift found (log-based, on the job's structured line).
- The 5xx, p95, refresh-failure and drift alerts close within 30 minutes once their data stops (`auto_close`). So the next failure pages again.
- SLOs (service targets) over 7 days: 99% of requests not 5xx, and 95% of requests within 2 s.
- One product dashboard, "Meridian: the whole product":
  - top row: website up; scoring up; data fresh (good refresh runs in the last 26 h); drift (the highest PSI on a top feature); scoring error budget; cost per 1,000 scores at list price;
  - below: latency p50/p95 against 2 s; cold starts against 15 s for scoring and the uptime check's 60 s timeout for the website; instances against the max; scores per hour by model version; refresh runs by outcome; drift checks by verdict; Airflow; every alert.

![The product dashboard's top row on Dec 3](figures/s6_dashboard_top.png)

*Figure 1. The product dashboard on Dec 3: website and scoring up (100% of regions passing), 2 good refresh runs in the last 26 h, 95.8% of the scoring error budget left over 7 days, $0.032 per 1,000 scores at list price. The full first screen is in [`figures/s6_dashboard_full.png`](figures/s6_dashboard_full.png).*

- The drift tile in Figure 1 is empty because the job was still running its Nov 28 image.
- The team then ran the job manually on Dec 3 at 19:33 UTC, on an image with #219's `job.py`. Since then the tile shows the latest run's highest PSI on a top feature, `la` each time: 0.491 on Dec 3, 0.5228 on Dec 4 and 0.5575 on Dec 5 in the job's log lines (the tile reads them to within 0.01). The chart draws a line per top feature.

**Logging.**

- Every scoring call, refresh step, deploy, drift check and retrain writes one structured JSON line to Cloud Logging (contract D5).
- These lines never contain an email, a name or a person id. The privacy test reads them to check this (#159).
- Six log-based metrics (five in `dashboard.tf`, one in `product.tf`) and the drift alert are built on these lines (#160, #171, #211, #219).

**Agent output quality.**

- [`monitor/fallback.py`](../monitor/fallback.py) applies phase 2's bias rule to the LLM-written texts on each refresh.
- A slice is judged at N ≥ 30. It is flagged when its whole Wilson interval (a confidence range for a rate) sits more than 0.10 above the overall fallback rate.
- An open flag posts to Slack ([`monitor/FALLBACK.md`](../monitor/FALLBACK.md), #177).
- [`tests/test_fallback.py`](../tests/test_fallback.py) replays phase 2's `#6921` gate bug (41 of 68 texts fell back). The flag is raised by itself.

**On-call console.** [`Model-Deployment/ops/`](../ops/README.md) shows every part of Meridian on one page, privately on an engineer's laptop: clients, pipeline steps, Actions on `main`, score latency, and PSI against the retrain line (#213).

### 5.2 Detecting Data Shift

**Method.** [`monitor/drift.py`](../monitor/drift.py) compares the input features of recent commits with a reference distribution, feature by feature, using two measures:

- PSI (Population Stability Index: a number for how much a feature's distribution moved), with 10 decile bins from the reference.
- Evidently AI's default per-feature statistical tests and its dataset-drift share (the share of features that drifted). Evidently 0.7.23 does not import under the pinned pandas 3.1.0. So `drift.py` reimplements Evidently's default stattests with scipy, and `test_drift.py` pins their behaviour.

**Reference distribution.**

- First design: the training distribution (2015–2022).
- After validation (§5.3): the latest calendar year whose labels have settled. It rolls forward with each refresh (`deploy.toml [drift] reference = "latest_year"`).

**Features watched:** the model's top 5 features: `la` (lines added), `nf` (files), `prior_bug_fixes`, `nd` (directories), `ld` (lines deleted).

**Drift on the real data, recorded before any tuning** (Nov 19, block `c5118b019d642a9b`, [`monitor/RESULTS.md`](../monitor/RESULTS.md) §1):

| Current window, against train (26,050 rows) | Rows | Top-5 PSI ≥ 0.2 | Features drifted | Retrain (rule as first written) |
|---|---|---|---|---|
| 2025–26, all | 7,238 | `prior_bug_fixes` **0.33** (median 5 → 1) | 8 of 16 (50%) | yes |
| Last 30 days, Sep 1 – Oct 1 2026 | 454 | `la` 0.28 (median 29 → 78.5), `prior_bug_fixes` 0.22 | 62% | yes |
| 2025–26, `--simulate` (every commit 10× larger) | 7,238 | all five | 75% | yes |

- The trigger used for the demo is real drift, not a planted one.
- `--simulate` stays for tests and for exercising the "not better, kept" branch.

**In production.**

- Every nightly refresh writes a D2 monitoring report to GCS ([`monitor/reports/`](../monitor/reports/)).
- The first nightly run (Nov 28, execution `meridian-refresh-cfk8j`) found PSI 0.4616 on `la` on block `2191749f1ff8d2ad`. Cloud Monitoring's drift alert fired to Slack (Figure 5).

### 5.3 Threshold for Triggering Retraining

How the thresholds were chosen ([`monitor/RESULTS.md`](../monitor/RESULTS.md) §4–7, #146; signed in #176):

- They live in `deploy.toml [drift]` and `[decay]`, and were checked on real data before use.
- The rule for judging a threshold was fixed first: it must stay quiet on validation 2023 (the year the model was selected on) and fire on 2025–26.
- Test 2024 was never used to tune anything.

| Rule | As first written | False alarms on val 2023 | **Signed threshold** | On val 2023 |
|---|---|---|---|---|
| **Data drift** | PSI ≥ 0.2 on a top-5 feature, against train | 7 of 12 months | **PSI ≥ 0.25 on any top-5 feature, last 30 days, against the latest settled year** | **0 of 12** |
| Dataset drift | ≥ 50% of features drifted retrains | 11 of 12 months | Reported only, never retrains by itself | n/a |
| **Model decay** | Newest quarter, paired lower bound < 0 | 2 of 4 quarters | **Newest settled half-year with ≥ 100 positives: retrain when the paired 95% lower bound against lines × files drops below 0** | **0 of 2** |
| PR-AUC drop | > 0.05 below the last window | 1 of 3 | Removed: PR-AUC falls with the base rate, and the paired comparison already carries it | n/a |

**Current state under the signed rules: retraining is due on both signals** ([`monitor/reports/d2_c5118_signed.json`](../monitor/reports/d2_c5118_signed.json)):

| Signal | Window | Result |
|---|---|---|
| Drift | 454 commits, Sep 1 – Oct 1 2026, against 2024's 3,762 | PSI on `la` **0.347** ≥ 0.25 |
| Decay | 2025H1, 103 positives | model − lines × files **[−0.010, +0.079]**: lower bound below 0 |

**Risks stated at sign-off:**

- The signed rules were chosen on the same validation months they are scored on. Also, 0.25 against a validation maximum of 0.229 is a small margin.
- 100 positives a half-year is about 1,600 commits at 2025's 6% rate, so a half-year may be skipped.
- A rolling reference follows slow drift. Decay is the backstop for that.

Service alerts (5xx, latency, uptime) page the team but never trigger retraining (`deploy.toml [service_alerts]`).

### 5.4 Automating the Retraining Pipeline

- When the D2 report's `retrain` flag is true (drift or decay crossed its signed threshold), the refresh job runs the retraining steps.
- The new model (the refit) must pass the promotion gate: the checks a new model must pass before it replaces the current one (the champion).

Each guideline step maps to code as follows:

| Guideline step | Implementation | Code |
|---|---|---|
| **Pull new data from the source** | The nightly Cloud Run job pulls new Apache Spark commits and Jira tickets, restores its caches from GCS (clone, Jira pull, SZZ cache: 831.4 MB), and rebuilds the data block (collect, history, scan, resolve, owners, join, graph, validate, publish), then the feature table and `history.pkl` | [`refresh/job.py`](../refresh/job.py), Cloud Scheduler `0 3 * * *` UTC |
| **Run the training pipeline** | `model.refresh --refit` retrains on the new block with the committed hyperparameters: 101 s on Cloud Run (the full Optuna search, 27.7 min, stays available in `model.yml`) | `Model-Pipeline/model/refresh.py`, `deploy.toml [retrain]` |
| **Validate and test the new model** | The **promotion gate**. On validation, the candidate's PR-AUC must beat the lines × files baseline by more than `min_lift`, and must not fall below the champion by more than 2√2 seed-noise SDs. Phase 2's bias checks must pass. The registry promotes only a gain above 2 SDs of seed noise | `Model-Pipeline/model/gate.py`, `model.toml [gate]`, `[registry]` |
| **If better, deploy to production** | `model.yml` on `main` re-runs the gate, pushes the model to Artifact Registry and moves the champion pointer; `deploy.yml` starts on its success and deploys through smoke test, canary and rollback (§3.2) | `model.yml`, `deploy.yml` |
| **If not, keep the existing model** | The gate exits **3** when it refuses a candidate; the job reports "not better, kept: the gate refused the refit, the champion stays" (green, a warning) and nothing is deployed. Any other failure exits non-zero and alerts | `refresh/job.py`, #178 |

**Two decisions made by the team, and why:**

1. The job stops at the gate (`[retrain] until = "gate"`).
   - Why: the registry versions a model by its git SHA and refuses to push from a container image. So a refit cannot be registered from inside the job ([`refresh/RUN-LOG.md`](../refresh/RUN-LOG.md) §14).
   - Promotion goes through `model.yml` on `main`, which runs the same gate plus the registry's noise rule (decided Nov 27, RUN-LOG §15).
   - The hand-off between the job's verdict and `model.yml` is currently started by a person.
2. The retrain switch is off in git (`[retrain] enabled = false`) until the team turns it on.
   - While it is off, the job logs "retrain due, switch off" and does nothing else (#169).
   - Every nightly run since Nov 28 has logged "retrain due", because drift is real.
   - So retraining has not run live. What follows comes from test runs.

**Shown on Cloud Run test runs** (Appendix B):

- T1: drift → refit → gate passed, in 7 m 57 s.
- T2: a refused refit was kept as "not better" with the champion unchanged.
- T3: a real failure went red and alerted.
- T4: a run with nothing new ended in 47 s.
- T5: `model.yml` → `deploy.yml` started in 3 s.

**Why a refit cannot beat the champion today.**

- New commits only add rows whose labels have not settled.
- The train (2015–2022) and validation (2023) windows do not move until the snapshot crosses into a new year.
- So the refit scores 0.40667, the champion's own score, and the gate correctly keeps the champion.
- The "better model is deployed" path is shown in two halves, T1 and T5, but not as one run with a genuinely better model (Appendix G).

### 5.5 Notifications for Model Retraining

All notifications go to Slack `#meridian-alerts`.

| Event | Sent by | Status |
|---|---|---|
| **New model deployed** | `deploy.yml` → [`notify.py`](../notify.py) (#168, #181) | Posted for real (Nov 28, Figure 4) |
| **Deploy stopped** (smoke test failed) | `deploy.yml` → `notify.py` | Posted for real (Nov 28, Figure 2) |
| **Canary failed, rolled back** / rollback failed | `deploy.yml` → `notify.py` | Posted for real (Nov 28, Figure 3) |
| **Drift found: retrain due** | Cloud Monitoring log-based alert on the job's drift line (#160, #171) | Fired for real on the nightly refresh of block `2191749f1ff8d2ad` (Figure 5) |
| **Retraining triggered**: not better, kept / refit passed gate / promoted | The refresh job (#174) | Built and tested; logged in T1–T3. The webhook has been attached since Nov 28. With the switch off, the job posts only on failure, so **no real post yet** |
| Service down, 5xx, p95, job failed | Cloud Monitoring alert policies (#160; the website's uptime alert in #206) | Connected to the same channel |
| Website deployed / website deploy stopped | `views.yml` → `notify.py --what site` (#198) | Posted on the website's deploys |
| LLM fallback slice flagged | `monitor/fallback.py` (#177) | Posts only on an open flag |

Slack never changes an outcome (#168, #178, #180):

- The Slack step is `continue-on-error`. A broken webhook is only logged.
- Anything that looks like an email is replaced with `[removed]`.
- Drift posts exactly once (`slack_drift = false` in the job).
- Only the last Cloud Run retry alerts, and the gate's own alert does not post next to the job's.

The messages as Slack showed them (only the apps' names appear; no person is in any message):

| | |
|---|---|
| *Figure 2.* The planted `wrong-risk` image, stopped at the revision's smoke test (run 46192113243) | ![deploy stopped](figures/s7_deploy_stopped.png) |
| *Figure 3.* The planted `slow` image: the canary failed on p95 and rolled back (run 46192460510) | ![canary failed, rolled back](figures/s7_canary_failed.png) |
| *Figure 4.* The normal run: `00009-rog` serves 100% (run 46192931699) | ![new model deployed](figures/s7_deployed.png) |
| *Figure 5.* Drift found on the nightly refresh, Cloud Monitoring's alert (block `2191749f1ff8d2ad`) | ![drift found](figures/s7_drift_found.png) |

---

## 6. Code Submission

All code is in the repository. Each item the guidelines require maps to files as follows.

### 6.1 Deployment scripts

| File | Purpose |
|---|---|
| [`Model-Deployment/bootstrap.sh`](../bootstrap.sh) | One-command deployment to a fresh GCP project: Terraform, image build, no-traffic revision, smoke test, traffic, teardown |
| [`.github/workflows/deploy.yml`](../../.github/workflows/deploy.yml) | Automated model deployment: registry pull, build, smoke test, canary, rollback, notification |
| [`.github/workflows/views.yml`](../../.github/workflows/views.yml) | Automated website deployment, same pattern |
| [`Model-Deployment/champion.py`](../champion.py) | Resolves the champion from the registry pointer (or the committed record) and checks its md5 |
| [`Model-Deployment/smoke.py`](../smoke.py), [`views_smoke.py`](../views_smoke.py) | Post-deploy verification against the model pipeline's own score (1e-9) |
| [`Model-Deployment/canary.py`](../canary.py) | 10% canary with error-rate, p95, split and model-identity checks |
| [`Model-Deployment/traffic.py`](../traffic.py) | Reads revisions and moves traffic, including rollback by name |
| [`Model-Deployment/plant.py`](../plant.py) | Plants a broken scorer, to prove the checks stop it |
| [`Model-Deployment/serve/`](../serve/) | The serving application, its build check, latency tool and tests |
| [`Model-Deployment/views/`](../views/) | The website's container start-up and system panel |

### 6.2 Connection to repository (CI/CD)

| File | Purpose |
|---|---|
| [`.github/workflows/model.yml`](../../.github/workflows/model.yml) | Train → gate → bias → registry push on `main` |
| [`.github/workflows/deploy.yml`](../../.github/workflows/deploy.yml) | `workflow_run` on `model.yml` success; `repository_dispatch champion-updated`; PR dry runs |
| [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml), [`infra.yml`](../../.github/workflows/infra.yml) | Tests on every PR and every push to `main`; Terraform and config checks when infrastructure or deploy config changes |
| [`infra/terraform/wif.tf`](../../infra/terraform/wif.tf), [`iam.tf`](../../infra/terraform/iam.tf) | Keyless GitHub → GCP sign-in, trusted for this repository's `main` only |

### 6.3 Monitoring and triggering retraining

| File | Purpose |
|---|---|
| [`Model-Deployment/monitor/drift.py`](../monitor/drift.py) | PSI and Evidently-style per-feature drift tests |
| [`Model-Deployment/monitor/decay.py`](../monitor/decay.py) | PR-AUC and paired bootstrap against the baseline on settled windows |
| [`Model-Deployment/monitor/report.py`](../monitor/report.py) | The D2 monitoring report: drift, decay, `retrain`, `why`, thresholds |
| [`Model-Deployment/monitor/check_thresholds.py`](../monitor/check_thresholds.py) | Re-runs the threshold validation on val 2023 |
| [`Model-Deployment/monitor/fallback.py`](../monitor/fallback.py) | LLM fallback-rate slice check |
| [`Model-Deployment/refresh/job.py`](../refresh/job.py) | The nightly job: data refresh → monitoring → retrain → gate → notifications |
| [`Model-Deployment/notify.py`](../notify.py) | Deployment notifications |
| [`infra/terraform/scheduler.tf`](../../infra/terraform/scheduler.tf) | The nightly trigger |

### 6.4 Environment configuration

The guidelines name `docker-compose.yaml` and `k8s.yaml`. Cloud Run is configured through Terraform, Dockerfiles and one config file instead:

| File | Purpose |
|---|---|
| [`Model-Deployment/deploy.toml`](../deploy.toml) | Every name, size, threshold, schedule and budget (contract D4), apart from the names of the log-based metrics, SLOs and dashboard, which are in the `.tf` files |
| [`Model-Deployment/deploy_config.py`](../deploy_config.py) | Reads `deploy.toml` for Terraform, workflows and scripts |
| [`infra/terraform/*.tf`](../../infra/terraform/), [`terraform.tfvars.example`](../../infra/terraform/terraform.tfvars.example) | The full GCP environment as code, except the secrets' values and the Slack connection, which a person adds once (§3.2) |
| [`serve/Dockerfile`](../serve/Dockerfile), [`refresh/Dockerfile`](../refresh/Dockerfile), [`views/Dockerfile`](../views/Dockerfile) | The three container images, each with its own `.dockerignore` |
| [`serve/requirements.txt`](../serve/requirements.txt), [`refresh/requirements.txt`](../refresh/requirements.txt), [`requirements.txt`](../../requirements.txt) | Pinned Python dependencies |
| [`Data-Pipeline/docker-compose.yaml`](../../Data-Pipeline/docker-compose.yaml) (run on the Airflow VM by [`airflow-startup.sh.tftpl`](../../infra/terraform/airflow-startup.sh.tftpl)) | Phase 1's Airflow stack |

### 6.5 Logs and monitoring

| File | Purpose |
|---|---|
| [`infra/terraform/monitoring.tf`](../../infra/terraform/monitoring.tf) | Uptime checks, alert policies; looks up the Slack channel connected in the console |
| [`infra/terraform/dashboard.tf`](../../infra/terraform/dashboard.tf) | Log-based metrics, the two SLOs, cost per 1,000 scores |
| [`infra/terraform/product.tf`](../../infra/terraform/product.tf) | The product dashboard (and the refresh-duration metric) |
| [`infra/terraform/budget.tf`](../../infra/terraform/budget.tf) | Budget and its alerts |
| Structured D5 log lines in `serve/app.py`, `refresh/job.py`, `deploy.yml` | One JSON line per event, with no personal data |
| [`Model-Deployment/ops/`](../ops/) | The on-call console |

**Tests:**

- [`Model-Deployment/tests/`](../tests/) and [`serve/tests/`](../serve/tests/) cover bootstrap, canary, champion, decay, config, drift, fallback, notify, ops, plant, refresh, report, serving history, smoke, speed, system, traffic, triggers, views deploy and views start (263 passing at #198).
- `ci.yml` runs the drift, decay, report, fallback, refresh, views-start, system, ops and serving tests on every PR and every push to `main`.
- `deploy.yml` runs the whole `tests/` folder on each of its runs, PR dry runs included.
- `infra.yml` runs the config and champion tests.

---
## 7. Video Submission

**Status: Pending.**

- The team will record the walk-through video on Dec 6 and add its link here before submission.
- The plan follows [`EXPO.md`](../EXPO.md), cut to what can be filmed with the retrain switch off and no better model.
- Each segment maps to an item of the guideline:

| Guideline item | Planned segment |
|---|---|
| 7.1 Fresh environment | A fresh GCP project and a fresh Cloud Shell, with no prior installation; Terraform installed from the pinned instructions |
| 7.2 Environment setup and dependencies | `bootstrap.sh` checks the tools, the sign-in and billing |
| 7.2 Running the automated deployment | `bootstrap.sh <project-id>` end to end on the fresh project (sped up). Then, on the team project, `deploy.yml` started by hand (`workflow_dispatch`; the workflow is enabled for the recording and disabled after, §3.3). With `plant = slow`: the planted slow image passes both smoke tests (`/health` names the champion, `/score` matches the model pipeline), fails the canary (10% of traffic to the new revision) on p95 (95% of requests are faster than this) and rolls back; Slack posts "canary failed, rolled back". With `plant = none`: the champion's image passes the canary, moves to 100%, and Slack posts "deployed". The automatic `model.yml` → `deploy.yml` start is shown from T5's runs (Appendix B), because no refit beats the champion yet (§5.4) and a push to `Model-Pipeline` would end with nothing to deploy |
| 7.2 Verifying the deployment | `curl /health` and `curl /score` on the new endpoint; *Check a push* on the website; the dashboard's SLO budgets, cost and scores by model version |
| Monitoring and retraining | The nightly refresh: the drift alert in Slack (Figure 5) and the job's "retrain due, switch off" line. The retrain → gate → "not better, kept" path is shown from T1's and T2's logs (Appendix B), since the retrain switch is off in git (§5.4) |
| 7.3 Length and quality | 5–10 minutes, screen recording with narration |

---

## 8. Evaluation Criteria: Self-Assessment

Each criterion, the evidence, and where the report shows it.

| # | Criterion | Evidence (where shown) | Assessment |
|---|---|---|---|
| 1 | **Correctness and completeness:** fully automated, no manual intervention | Terraform builds the project (§3.2). `bootstrap.sh` deploys from zero with only a login and a project id (§3.4). `deploy.yml` deploys every new champion with smoke test, canary and rollback (§3.2). The nightly job refreshes and monitors; its retrain step is built and tested (T1, T2, Appendix B), but its switch is off in git (§5.4). `/score` matches the model pipeline to 1.1e-16 (#148). Planted faults never received traffic (§3.2, Figures 2–3) | **Met.** Two deliberate hand-offs remain: `deploy.yml` is held disabled during the freeze (§3.3), and a team member starts `model.yml` after the job's gate verdict (§5.4) |
| 2 | **Documentation and replication steps:** setup, deployment, validation | §3.4 and [`DEPLOY.md`](../DEPLOY.md): prerequisites, permissions, one command, what it does, verification, next steps, costs, teardown, troubleshooting from real failures. Also [`infra/terraform/README.md`](../../infra/terraform/README.md) | **Met.** A teammate's fresh-project run on Dec 3 reached a working `/score` with the champion's exact risk; its one failure is now handled by the script (#229) (§3.4.4) |
| 3 | **Model optimization (edge)** | Not applicable: cloud deployment (§4) | n/a |
| 4 | **Automated CI/CD integration:** deploy when new model versions are pushed | `model.yml` on push to `main` → registry → `deploy.yml` via `workflow_run` (one workflow starts when another finishes), started 3 s later (T5, Appendix B). Keyless sign-in through Workload Identity: GCP trusts this repository's `main` branch, with no stored key (§3.3) | **Met** |
| 5 | **Logs and monitoring:** deployment tracked, issues found quickly | Structured logs with no personal data; uptime checks from 3 regions; 6 alert policies; 2 SLOs (service-level objectives: 99% of requests not 5xx, 95% within 2 s); product dashboard; deploy run summaries; Slack for deploy outcomes and alerts (§5.1, §5.5, §6.5, Figures 1–5) | **Met** |
| 6 | **Model monitoring and retraining:** decay and shift, automatic retrain and redeploy | Drift and decay checked on every refresh (§5.1–5.2): drift by PSI (how far a feature's distribution has moved) and Evidently tests; decay by paired PR-AUC (ranking quality against the lines × files baseline). Thresholds validated with 0 false alarms on validation (§5.3). Drift → refit → gate on Cloud Run in 7 m 57 s (T1). "Not better, kept" proven (T2). A real drift alert fired (Figure 5) | **Largely met.** A promotion of a genuinely better model that moves traffic is shown in two halves, not as one run, since no better model exists yet (§5.4). The "retraining triggered" Slack post is built but not yet sent for real |
| 7 | **Video demonstration** | §7 | **Pending** |

---

## Appendix A. Pass bars, written before the runs

- The team wrote these bars in [PLAN §6](../PLAN.md) before any run.
- The runs then measured each one. The last column points to the run, file or section that shows the result.
- "Met in two halves": each half of the loop was measured in its own run. One end-to-end run waits for a refit that beats the champion (§5.4) and for the registry to accept refits (Appendix G).

| What | Bar | Result | Status | Shown in |
|---|---|---|---|---|
| From zero | `bootstrap.sh` on a fresh project gives a working `/score`, with no manual step but the login and project id | Run Dec 3 by a teammate: `/score` gave the champion's risk (to 1e-9) in about 28.5 min; the first apply stopped at the Airflow VM, and the script now re-applies by itself (#229) | **Met**, given §3.4.1's prerequisites (a project with billing; Terraform installed) | §3.4.4; Appendix F |
| Endpoint correct | `/score` = `p9.py` for 20 validation commits, to 1e-9 | max difference 0.0; by SHA 1.1e-16 (#148); every deploy re-checks to 1e-9 | **Met** | #148; `smoke.py` on every deploy |
| No names | none in any response or log over 1,000 scored commits | 0 hits (#159); website live check Dec 1: 50 API pages and 80 exports, 0 names | **Met** | [`reports/serve_no_names.json`](../reports/serve_no_names.json) |
| Latency | p95 ≤ 2 s warm, cold start ≤ 15 s | p95 0.333 s; cold 10.0 s and 14.4 s | **Met** (0.6 s margin on cold start) | Appendix C; [`reports/serve_latency.json`](../reports/serve_latency.json) |
| Deploy | a new champion serving within 15 min of `model.yml`, no hands | trigger in 3 s (T5); a manual run on `main` reached 100% in 5 m 59 s with the canary | **Met in two halves** | Appendix B (T5); Appendix C |
| Rollback | a planted broken image never takes traffic | `wrong-risk`: 0% traffic; `slow`: canary failed, rolled back in 5 s; champion on 82 of 82 `/health` samples | **Met** | [`reports/live_session/RUN-LOG.md`](../reports/live_session/RUN-LOG.md); Figures 2–3 |
| Drift | a planted shift crosses the threshold, a clean sample doesn't | `test_drift.py`; `--simulate` gives PSI ≥ 3 on `la`, `nf`, `nd`, `ld` | **Met** | §5.2 |
| Retrain | drift → retrain → "not better" keeps the old model; a better model gets deployed | "not better, kept": T2; refit to the gate: T1; no better model exists to deploy | **Half met** | Appendix B (T1, T2) |
| Alerts | Slack hears: retrain triggered, new model deployed, deploy rolled back, drift found | 3 of the 4 posted for real (Figures 2–5); retrain triggered logged only | **3 of 4** | §5.5 |
| Cost | under $5 for the phase (raised to $10 on Nov 28 for the Airflow VM and the expo's warm instances); budget alerts at 50, 90, 100% of $25 | budget applied Nov 19, its end moved to Dec 31 by #240 (applied Dec 5); the phase's spend to be read from billing at submission | **Pending** (Appendix D) | Appendix D |
| Refresh speed | new block to monitoring report ≤ 10 min | 7 m 57 s warm with new commits; 6 m 2 s on the first nightly | **Met** | Appendix C; RUN-LOG §15–16 |
| Retrain speed | drift to a new champion in the registry ≤ 15 min | job to gate verdict 101 s (T1); `model.yml` to registry 2 m 26 s (T5) | **Met in two halves** | Appendix B (T1, T5) |
| Deploy speed | build ≤ 3 min cached | 18–28 s cached on Actions (#182; [`reports/live_session/RUN-LOG.md`](../reports/live_session/RUN-LOG.md)) | **Met** | Appendix C |

## Appendix B. Integration tests on Cloud Run (T1–T5)

- When: Nov 26–27. Source: [`refresh/RUN-LOG.md`](../refresh/RUN-LOG.md) §15, #179.
- How: one-off images built from `main` `b24a698` on a branch that was never merged. `main`'s retrain switch stayed off.
- Terms: a refit retrains the model with its committed parameters; the gate decides whether the refit may replace the champion (the model in production); exit 3 means the gate refused.

| Test | Setup | Time | Result |
|---|---|---|---|
| **T1** drift → refit → gate | `[retrain] enabled = true`; 649 new commits, PSI 0.4401 on `la` | 7 m 57 s (refit 101 s) | **PASS.** "Refit passed gate; stopped there, nothing registered"; one "retrain triggered" message, no duplicate drift message |
| **T4** nothing new | the T1 image again | 47 s | **PASS.** Exit 0, no alert |
| **T2** not better, kept | gate made to refuse (`min_lift = 0.5`) | 8 m 39 s | **PASS.** Gate exit 3; "not better, kept"; green |
| **T3** a real failure | `until = "nope"` | 2 attempts | **PASS.** Exit 1, "refresh job failed at retrain", never "not better"; red |
| **T5** `model.yml` → `deploy.yml` | `model.yml` started manually on `main` | `model.yml` 2 m 26 s; `deploy.yml` started 3 s later, green in 56 s | **PASS.** Champion unchanged, so "already serves, nothing to deploy" |

- Cost: about 1,960 s of job time at 2 vCPU and 8 GiB: about $0.10 at Cloud Run jobs' list price in us-east1, $0.000018 per vCPU-second and $0.000002 per GiB-second (RUN-LOG §19).
- Two findings, both fixed in #180 (Appendix F): a duplicate alert on a refused refit; a deterministic failure retried and alerted twice.

## Appendix C. Latency, cold start and speed

- Tool: `serve/latency.py` against the live service, Nov 25 ([`reports/serve_latency.json`](../reports/serve_latency.json), #170, #175).
- Terms: p50 = half of requests are faster; p95 = 95% are faster; warm = an instance is already running.

| | p50 | p95 | max | Bar |
|---|---:|---:|---:|---|
| 200 warm calls, 0 errors | 0.220 s | **0.333 s** | 0.841 s | p95 ≤ 2 s |
| by SHA | 0.209 s | 0.324 s | | |
| as a push | 0.292 s | 0.335 s | | |

- Cold start = the wait when a scaled-to-zero service starts its first instance. Measured from Cloud Run's start-up events on two revisions:

| Cold start (Cloud Run start-up events) | To ready | App load | First score | Total | Bar |
|---|---:|---:|---:|---:|---|
| `meridian-risk-00002-jow` | 9.8 s | 8.7 s | 0.20 s | **10.0 s** | ≤ 15 s |
| `meridian-risk-00003-biw` | 14.1 s | 13.0 s | 0.21 s | **14.4 s** | ≤ 15 s |

- Speed of each pipeline stage, before and after the team's changes:

| Stage | Before | After | Bar | Source |
|---|---|---|---|---|
| Data refresh | phase 1's full update, 480 s | 7 m 57 s warm with new commits on Cloud Run; 45 s with nothing new | ≤ 10 min | RUN-LOG §10, §13, §15 |
| Push scoring | 1.88 s (replays history) | 21 ms (precomputed `history.pkl`) | p95 ≤ 2 s | #140, #148 |
| Retrain | full Optuna search, 27.7 min | refit with committed parameters, 101 s to the gate | ≤ 15 min | RUN-LOG §15 |
| Image build | every new champion reinstalled all packages | 67 s cold, 3 s after a `serve/` change locally; 18–28 s cached on Actions | ≤ 3 min cached | #182, live session |
| Deploy | | manual run on `main` to 100% with the service checked: 5 m 59 s (3 min of it the canary) | ≤ 15 min | live session |

## Appendix D. Cost

- Target: under $10 for the phase. It was raised from $5 on Nov 28 for the Airflow VM and the expo's warm instances.
- Budget: $25 for Nov 17 – Dec 31 (extended past the expo in #240, applied Dec 5), alerts at 50, 90 and 100%, counted before credits. The alerts are emailed to the billing account's admins and users; no team emails are set, and they don't go to Slack. With credits applied the bill shows $0 and no alert would fire (`deploy.toml [budget]`, #138).
- Idle cost of the services: about $0. Cloud Run bills only while a request runs; the buckets keep no soft-deleted copies; alerts, uptime checks, dashboard, SLOs and log-based metrics are free at this volume ([`infra/terraform/README.md`](../../infra/terraform/README.md)).
- The one idle cost is the Airflow VM: about $12 a month on its ~4 h daily window, about $5 for the rest of the phase (approved Nov 25, applied Nov 27).
- Measured: integration tests about $0.10; a nightly refresh run about 2 cents (6–11 minutes at 2 vCPU and 8 GiB, Cloud Run jobs' list price; RUN-LOG §19); $0.032 per 1,000 scores at list price on the dashboard (Dec 3).
- Not yet read: the actual spend for Nov 17 – Dec 7 (before credits) and whether any budget alert fired. Both come from the billing page at submission. It will not yet show the expo's warm instances (the evening of Dec 7 to 2 PM on Dec 8).

## Appendix E. Interface contracts (D1–D5)

- The team fixed these contracts on day 1, so that no team member's work waited on another's code ([`docs/deployment/README.md`](../../docs/deployment/README.md)).
- Each contract is enforced by a test or a check, not by agreement alone:

| Contract | What it fixes | How it is enforced |
|---|---|---|
| **D1** endpoint | `/health`, `/score` request and response, error codes | serve tests; `smoke.py` on every deploy |
| **D2** monitoring report | `run_id`, `at`, `n_new`, `drift`, `decay`, `retrain`, `why`, `simulated`, `thresholds` | `test_report.py` pins every field the job reads (#152) |
| **D3** retrain → deploy | `repository_dispatch champion-updated` with `{version, md5, reason, report}` | `deploy.yml` refuses a payload that is not the registry pointer's champion (#173) |
| **D4** names and config | `deploy.toml`: every name, threshold, schedule, budget, apart from the names of the log-based metrics, SLOs and dashboard, which are in the `.tf` files | `test_deploy_config.py`; no `.tf` file or workflow hard-codes a name that `deploy.toml` holds |
| **D5** log lines | one JSON line per event (`score`, `refresh`, `deploy`, `drift`, `retrain`); never an email, name or person id | log-based metrics and the drift alert read them (#160, #171, #211, #219); the privacy test reads them (#159) |

- Phase 2's model contract carries into serving. The champion's version and md5 are checked three times: when `deploy.yml` stages it, when the image builds, and when the service starts.
- The feature table's md5 must equal the champion's `features_md5`.

## Appendix F. What broke and how it was fixed

Each row: what broke, how it showed, the fix and what now stops it, and the record.

| What broke | How it showed | Fix, and what now stops it | Source |
|---|---|---|---|
| The smoke test could not catch a scorer bug | It compared `/score` with `serve/`'s own code, so a bug would agree with itself | Expected risk now comes from the model pipeline; a test fails if it is computed through `serve` | #157 |
| A quiet scorer bug (a feature read as 0) | `/health` correct, build check passes, only `/score` wrong: 0.48709 vs 0.49469 | Caught by the smoke test in a PR dry run; nothing pushed. The smoke test runs on every deploy | #158, run 45541785353 |
| Every retrain failure looked like "not better, kept" | A crash or out-of-memory kill would have shown green with no alert | The gate exits 3 only on a refusal; anything else alerts. T2 and T3 showed both paths | #178; T2, T3 |
| Duplicate alerts and repeated publishes on retry | T2/T3: the gate's own alert next to the job's; a deterministic failure retried the whole job | Retrain subprocess runs without alert secrets; only the last attempt alerts | #180 |
| The refresh job's first cloud runs | `curl` missing; 5.15 GiB peak over 4 GiB; a cold run did not fit in 1 h | `curl` added; 8 GiB; 2 h limit; caches kept in GCS | RUN-LOG §9–11, #162, #166 |
| Drift and decay rules as first written | False alarms on validation: 7 of 12, 11 of 12, 2 of 4 windows | Signed rules: 0 false alarms on validation | #146, #176 |
| A negative `Content-Length` | `-1` read to the end: 20 MB taken in with no answer | Refused with 400; a serve test checks it | #143 |
| The 413 test flaked on Windows | About 1 run in 3: Windows reset the connection on a client still sending | Drain up to 4× the cap before answering | #143 |
| CI broke when two PRs met | The infra job ran `test_drift.py` without numpy or scipy | Each test runs in the job that has its dependencies | #142 |
| Every new champion rebuilt the image's packages | Model build ARGs came before `pip install` | ARGs moved after it: 3 s cached | #182 |
| The website could not call the model | CORS origins not set on the service: preflight (the browser's permission request) got 403 | `deploy.yml` sets `MERIDIAN_CORS_ORIGINS` from the website's URLs on each deploy; verified Dec 1 (website origin 204, other origins 403) | #201, RUN-LOG §17 |
| The website failed to start on Cloud Run | The data block had never been uploaded; then, without indexes, start-up passed the 4 min probe | Block uploaded and checksummed; 6 indexes built (start 43 s → 17 s locally); ready in 102 s | RUN-LOG §17 |
| A fresh project's first apply failed | The Airflow VM was created at 06:01 UTC and its schedule stopped it at once | `bootstrap.sh` re-applies once by itself | #229 |
| Unsafe LLM text passed the gate | A link, shell command or echoed prompt shipped as LLM text | Always a miss; none of 1,366 cached replies trips it | #165 |

## Appendix G. Limitations and open items

**Limitations of the deployed system:**

- A refit cannot beat the champion yet. The train and validation windows move only when the snapshot crosses into a new year. So drift fires on every nightly run, but a retrain has nothing new to learn from (refit 0.40667 = champion).
- The registry cannot take a refit from the job. It versions by git SHA and refuses pushes from an image. Planned, not built: version retrains as `<sha>-<block run_id>` and join the two halves of the loop.
- Two hand-offs are deliberate: `deploy.yml` is held disabled between supervised runs during the freeze, and a team member starts `model.yml` after the job's gate verdict.
- The cold-start margin is 0.6 s on one revision. One instance stays warm during the expo.
- Alerts and SLOs also count the uptime check and no-traffic revisions (revisions deployed but given 0% of traffic), because Cloud Run's metrics cannot tell paths apart. A failed smoke test on a no-traffic revision can therefore page.
- The fallback check misses slices under 30 texts. With no LLM in the job, it often has nothing to judge.
- `prior_bug_fixes` falls year on year (median 12 in 2016, 1 in 2025–26). It is not yet known whether this is Spark maturing or fixes not yet found at the snapshot. Each year needs re-reading at a later snapshot.

**Open before submission:**

| Item | Section |
|---|---|
| Walk-through video and its link | §7 |
| One real "retraining triggered" Slack post (a manual run with the switch on) | §5.5 |
| The phase's actual spend from the billing page, and whether any budget alert fired | Appendix D |

**After grading:** `terraform apply -var allow_team_destroy=true`, then `terraform destroy`. `meridian-models` is released, not deleted, so phase 2's versions remain.

## Appendix H. Sources

[PLAN](../PLAN.md) · [DEPLOY.md](../DEPLOY.md) · [EXPO.md](../EXPO.md) · [deploy.toml](../deploy.toml) · [Terraform README](../../infra/terraform/README.md) · [drift and decay results](../monitor/RESULTS.md) · [fallback report](../monitor/FALLBACK.md) · [refresh job run log](../refresh/RUN-LOG.md) · [live session run log](../reports/live_session/RUN-LOG.md) · [latency](../reports/serve_latency.json) · [no names](../reports/serve_no_names.json) · [deploy.yml](../../.github/workflows/deploy.yml) · [model.yml](../../.github/workflows/model.yml) · [views.yml](../../.github/workflows/views.yml) · [deployment contracts](../../docs/deployment/README.md) · [phase 2 report](../../Model-Pipeline/report/REPORT.md) · pull requests #136–#240
