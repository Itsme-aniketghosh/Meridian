# Meridian: Model Deployment Report

Phase 3 · Submitted December 7, 2026 · Code freeze tag `freeze-dec3` (Dec 3), expo freeze tag `expo-freeze-2026-12-04` (Dec 4); #234 and #235 merged after the code freeze.

| | |
|-|-|
| Model | Defect-risk random forest, the phase 2 champion: scores a push for review priority |
| Repository | `Itsme-aniketghosh/Meridian`, branch `main` |
| Target | Google Cloud Platform, region `us-east1` |
| Endpoint | Cloud Run service `meridian-risk` (`GET /health`, `POST /score`) |
| Website | Cloud Run service `meridian-views`, which calls the endpoint |
| Automation | Terraform; GitHub Actions (build, test, deploy, canary, rollback); a nightly Cloud Run job (refresh, monitoring, retraining) |
| Monitoring | Cloud Logging, Cloud Monitoring (uptime checks, 6 alert policies, 2 SLOs, a dashboard), Slack |
| Replication | One script, [`bootstrap.sh`](../bootstrap.sh); full guide in [`DEPLOY.md`](../DEPLOY.md) |
| Video | **[Watch the video](https://drive.google.com/file/d/1AXIzvESzLH6YW0i2SsXpzvMhq31x1O-w/view)** (§7) |

Sections 1–8 follow the order of the course's *Model Deployment Submission Guidelines*. Each claim names the run, file or pull request (`#N`) behind it. The pass bars were written before the runs (Appendix A); open items are in Appendix E.

## Contents

1. [Overview](#1-overview)
2. [Cloud vs. edge](#2-cloud-vs-edge)
3. [Cloud deployment on GCP](#3-cloud-deployment-on-gcp)
4. [Edge deployment](#4-edge-deployment)
5. [Model monitoring and retraining](#5-model-monitoring-and-retraining)
6. [Code submission](#6-code-submission)
7. [Video](#7-video)
8. [Self-assessment](#8-self-assessment)
- Appendices: [A. Pass bars](#appendix-a-pass-bars) · [B. Integration tests](#appendix-b-integration-tests-on-cloud-run) · [C. Cost](#appendix-c-cost) · [D. What broke](#appendix-d-what-broke-and-how-it-was-fixed) · [E. Limitations and open items](#appendix-e-limitations-and-open-items) · [F. Sources](#appendix-f-sources)

## 1. Overview

- Phases 1 and 2 ran locally and in GitHub Actions. Their only cloud parts were the model registry and CI's keyless sign-in.
- Phase 3 puts the model behind a public HTTPS endpoint on Google Cloud, with no manual deploy steps.
- **The model** is phase 2's champion, a scikit-learn random forest that ranks Apache Spark pushes by the risk that they introduce a bug.
  - Validation (2023) PR-AUC 0.4067, against a base rate of about 0.12.
  - Held-out 2024: beats the lines × files baseline by +0.054 PR-AUC [+0.028, +0.081], paired.
  - Version `85b4684ae336…`, `model.joblib` md5 `2a0c9cc6…` ([phase 2 report](../../Model-Pipeline/report/REPORT.md)).
- **What runs:**
  - `meridian-risk`, the endpoint. The champion and its precomputed history are baked into the image, and their md5s are checked at build and at start.
  - `deploy.yml`: pulls the champion, builds, smoke-tests, deploys a revision with no traffic, runs a 10% canary for 3 minutes, then moves to 100%. Any failure rolls back.
  - `meridian-refresh`, a nightly Cloud Run job: pulls new Spark commits and Jira tickets, rebuilds the data, checks drift and decay. With the retrain switch on it refits and runs the promotion gate. The switch is off in git (§5.4).
  - Cloud Monitoring and Slack for alerts. The website uses the live model on its *Check a push* page.
- `deploy.toml` holds every name, threshold, schedule and budget. Terraform, the workflows and the scripts all read it.

### Results

| Area | Result | Evidence |
|-|-|-|
| Endpoint correct | 20 validation commits: max difference 0.0 from the model pipeline; by SHA 1.1e-16 (bar 1e-9) | #148 |
| No names | 1,000 scored commits, every response and log line: 0 emails, person ids or names | [`serve_no_names.json`](../reports/serve_no_names.json), #159 |
| Latency | p95 333 ms over 200 warm calls (bar 2 s); cold start 10.0 s and 14.4 s (bar 15 s) | [`serve_latency.json`](../reports/serve_latency.json) |
| Bad image never serves | Nov 28 on `main`: a wrong-score image stopped at 0% traffic; a slow image failed the canary (p95 2,660 ms) and rolled back in 5 s | [live session log](../reports/live_session/RUN-LOG.md), #181, #183 |
| Real drift | First nightly refresh (Nov 28): PSI 0.4616 on `la`, threshold 0.25 | [`refresh/RUN-LOG.md`](../refresh/RUN-LOG.md) §16 |
| Thresholds | First rules false-alarmed on 7 of 12, 11 of 12 and 2 of 4 validation windows; the signed rules on 0 | [`monitor/RESULTS.md`](../monitor/RESULTS.md) §4–7 |
| Retraining | Drift → refit → gate on Cloud Run in 7 m 57 s; a refit that isn't better is refused and the champion kept; `deploy.yml` starts 3 s after `model.yml`. No refit has beaten the champion yet | RUN-LOG §15, #179 |
| Replication | `bootstrap.sh` on a fresh project, Dec 3, by a teammate who didn't build it: working `/score` in about 28.5 min | §3.4, #229 |
| Cost | Integration tests about $0.10; monitoring $0; $25 budget with alerts | Appendix C |

### Architecture

```mermaid
flowchart LR
  gh["GitHub: main"] -->|"model.yml: train, gate, bias, registry push"| reg[("Artifact Registry<br/>meridian-models<br/>champion")]
  gh -->|"model.yml green (workflow_run)"| dep["deploy.yml"]
  reg --> dep
  dep -->|"build, smoke test, no-traffic revision,<br/>smoke test, canary 10% for 3 min, 100%, smoke test"| risk["Cloud Run<br/>meridian-risk<br/>GET /health · POST /score"]
  dep -.->|"any failure after the move"| rb["rollback to the<br/>revision before"]
  site["Cloud Run<br/>meridian-views<br/>the website"] -->|"Check a push"| risk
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

## 2. Cloud vs. edge

- **Cloud:** Google Cloud Platform, `us-east1`, on Cloud Run (a service for the endpoint and the website, a job for refresh and retraining).
- **Why not edge:** scoring a push needs the repository's whole commit history (7.6 MB of precomputed state), the callers are CI and the website, and there is no device or offline use ([PLAN §2](../PLAN.md)). §4 doesn't apply.

| GCP service | Used for |
|-|-|
| Cloud Run service | `meridian-risk` (endpoint) and `meridian-views` (website). Scales to zero, so idle costs $0. The model is a 5 MB forest and needs no GPU |
| Cloud Run job + Cloud Scheduler | `meridian-refresh`, nightly; billed only while it runs |
| Artifact Registry | `meridian-models` (model registry, from phase 2) and `meridian-images` (containers) |
| Cloud Storage | Data block, monitoring reports, caches. Private: the block holds real names |
| Cloud Logging, Cloud Monitoring | Logs, uptime checks, alerts, SLOs, dashboard; $0 at our volume |
| Secret Manager | Slack webhook, the job's GitHub token, Airflow passwords |
| Compute Engine | `meridian-airflow`, phase 1's Airflow, 01:45–06:00 UTC daily |
| Workload Identity Federation | Keyless sign-in from GitHub Actions on `main` (the university blocks service-account keys) |

Rejected: Vertex AI (always on, about $70+ a month for a 5 MB model), GKE (a cluster for one container), Cloud Functions (the model would need repackaging), Cloud Composer ($300–400 a month).

## 3. Cloud deployment on GCP

### 3.1 Deployment service

| Guideline item | On Cloud Run |
|-|-|
| Container | `serve/Dockerfile`, `python:3.11-slim`, non-root; 1 vCPU, 1 GiB, 20 requests per instance, 30 s timeout |
| Scaling | 0 to 2 instances; one kept warm for the expo (evening of Dec 7 to 2 PM on Dec 8) |
| Load balancing | Google's front end: HTTPS, spread across instances and across revisions by traffic share |
| Versioning | Each deploy is a revision tagged `c-<model version>`; rollback is by revision name |
| Traffic | New revision at 0% → smoke test → 10% canary for 180 s → 100% → smoke test |
| Trigger and limits | Public HTTPS (no personal data goes out); CORS for the website only; body cap 256 KB |

The endpoint (contract D1):

```
GET  /health -> 200 {"ok": true, "model": {"version", "md5"}}
POST /score  {"repo": "apache/spark", "sha": "<a commit in the block>"}
          or {"repo": "apache/spark", "numstat": [[added, deleted, "path"], ...], "subject": "...", "author_email_hash": "<sha256>"}
          -> 200 {"risk", "percentile_val", "p9": {"rule", "alert"}, "model": {"version", "md5"}, "features_version"}
             400 bad body · 413 too large · 422 a repository the model wasn't trained on
```

- Serving uses the same feature code as training (`p9.push_features`), so the two can't drift apart (#140).
- History is precomputed into `history.pkl`, so a push scores in 21 ms instead of 1.88 s (#148, #149).
- The image won't build, and the service won't start, unless the model's version and md5 match the champion (#143, #148).

### 3.2 Deployment automation

- Terraform ([`infra/terraform/`](../../infra/terraform/README.md)) builds every GCP resource from `deploy.toml`. Applied Nov 19 (4 imported, 46 added); a full plan from `main` on Dec 5 printed "No changes" (RUN-LOG §19).
- Two things were done once by hand: connecting Slack to Cloud Monitoring (Google offers it only in the console) and adding each secret's value, so no secret is in git or in Terraform's state.
- Each job has its own service account with only the roles it needs. A guard stops Terraform from deleting CI's sign-in, the registry or a bucket (#161).

[`deploy.yml`](../../.github/workflows/deploy.yml) against the guideline:

| Guideline | How `deploy.yml` does it |
|-|-|
| Pull the latest model | Reads the registry's champion pointer, downloads the model and checks its md5 ([`champion.py`](../champion.py)) |
| Deploy or update | Build → smoke test on the runner → push → revision at 0% → smoke test → 10% canary → 100% → smoke test. On an automatic trigger, if the champion already serves, it ends green with nothing built; a run by hand deploys anyway |
| Monitor and log the status | Run summary, a JSON `deploy` log line, a Slack post, and scores per hour by model version on the dashboard |

- Smoke test: `/health` names the champion, and `/score` for a fixed commit matches the model pipeline's own score within 1e-9. It compares with the pipeline, not the server's code, so a scoring bug can't agree with itself (#157).
- The canary stops on an error rate over 1%, p95 over 2 s, or a reply from an unknown model (#181).
- Any failure after traffic moves sends 100% back to the previous revision.

Planted broken images, Nov 28 on `main` (#158, #183):

| Run | Fault | Outcome |
|-|-|-|
| 46192113243 | Wrong score (one feature read as 0) | Stopped at the revision's smoke test; 0% traffic; Slack "deploy stopped". The runner's own smoke test is skipped for this test, so main's check is the one shown stopping it |
| 46192460510 | 2.5 s per score | Failed the canary (p95 2,660 ms), rolled back in 5 s |
| 46192931699 | None | Canary passed (p95 231 ms, 0 errors in 360 calls); 100% |

- `/health` named the champion on 82 of 82 samples during all three runs.
- The website deploys the same way through [`views.yml`](../../.github/workflows/views.yml) (#198).

### 3.3 Connection to repository

| Trigger | Workflow | What it does |
|-|-|-|
| Push to `main` touching `Model-Pipeline/**` | `model.yml` | Trains, runs the gate and bias checks, pushes a promoted model to the registry |
| `model.yml` succeeds on `main` | `deploy.yml` | Deploys the new champion; started 3 s after `model.yml` in T5 |
| `repository_dispatch champion-updated` | `deploy.yml` | Deploys the named champion if it matches the registry pointer (#173) |
| Pull request | `deploy.yml` | Dry run: build and smoke test, nothing pushed |
| Manual | `deploy.yml`, `views.yml` | Deploy on demand |
| Every PR and push to `main` | `ci.yml`, `infra.yml` | Tests; Terraform and config checks |

- Sign-in is by Workload Identity Federation, trusted for this repository's `main` branch only ([`wif.tf`](../../infra/terraform/wif.tf)).
- Since Nov 28, `deploy.yml` is disabled except during supervised deploys, so no merge changes the model between the code freeze and the expo. The triggers are unchanged.

### 3.4 Replication

**Setup** ([`DEPLOY.md`](../DEPLOY.md) has the full guide and troubleshooting)

- A GCP project with billing linked; project owner, plus Billing Account Administrator or Costs Manager for the budget.
- Easiest in Cloud Shell, which has `gcloud`, `docker`, `python3`, `curl` and `git`. Its own Terraform (`/google/bin/terraform`) is not the pinned version: install 1.16.4 from the [Terraform README](../../infra/terraform/README.md#run-it) (five lines).
- On a laptop: Python ≥ 3.11, Terraform ≥ 1.7, Google Cloud CLI, Docker ≥ 23. `bootstrap.sh` checks each and stops with a message if one is missing.

**Deploy**

```bash
git clone https://github.com/Itsme-aniketghosh/Meridian && cd Meridian
Model-Deployment/bootstrap.sh <your-project-id>
```

- The script checks tools and billing, creates Terraform's state bucket and runs `terraform apply` (a second time if a fresh project's first apply stops, #229). It then takes the committed champion, builds and pushes the image, deploys a revision with no traffic, smoke-tests it, moves all traffic and smoke-tests the service.
- `--dry-run` prints every command; a re-run skips finished steps; `--destroy` tears everything down.

**Verify**

```bash
URL=$(terraform -chdir=infra/terraform output -raw risk_url)

curl -s "$URL/health"
# {"ok": true, "model": {"version": "85b4684ae33697e771ba4defa5cc4cb5618bcd6a", "md5": "2a0c9cc656b43fc4e471c70223c4b4ca"}}

curl -s -X POST "$URL/score" -H 'Content-Type: application/json' \
     -d '{"repo": "apache/spark", "sha": "3d819389819557523f373c192f88a594b665734d"}'
# risk 0.4946872061692944
```

- `Model-Deployment/smoke.py --url "$URL" --version … --md5 …` checks the score against the model pipeline to 1e-9. `terraform output dashboard_url` gives the dashboard.
- A fresh project scores known commits only. To score new pushes, run the refresh job once and then `REDEPLOY=1 bootstrap.sh` (DEPLOY.md, "Next steps").

**Replication record, Dec 3.** A teammate who didn't build it ran `bootstrap.sh` on a new project under a separate trial account.

- The first `terraform apply` stopped: the Airflow VM's own schedule shut it down 24 s after it was created. A second apply finished in 4 min. `bootstrap.sh` now re-applies by itself (#229).
- Both smoke tests passed: risk 0.4946872061692943 against the champion's 0.4946872061692944. About 28.5 min in all.
- Hand steps beyond the login and project id: creating the project and installing Terraform, both prerequisites above.
- `--destroy` removed all 101 resources (one retry after a Cloud Shell network error), then the project was deleted.

## 4. Edge deployment

Not applicable: Meridian is deployed to the cloud only (§2). The optimization that mattered was moving history replay out of the request (1.88 s → 21 ms).

## 5. Model monitoring and retraining

- A commit's label (did it introduce a bug?) can take up to 365 days to settle, so accuracy on fresh traffic isn't known in real time.
- Monitoring therefore has three layers: data drift every night (the early signal), model decay on windows whose labels have settled, and service health all the time.

### 5.1 Decay and data shift

- Decay metric: PR-AUC, judged by its paired bootstrap difference against the lines × files baseline, because PR-AUC alone falls whenever the base rate falls ([`decay.py`](../monitor/decay.py)).

| Half-year | Positives | PR-AUC | Model − lines × files [95% CI] |
|-|-|-|-|
| 2023H1 | 255 | 0.439 | +0.104 [+0.063, +0.141] |
| 2023H2 | 231 | 0.380 | +0.068 [+0.029, +0.102] |
| 2025H1 | 103 | 0.213 | +0.032 [−0.016, +0.083] |

- In 2025H1 the interval includes 0, so the model's edge over the baseline is no longer clear: a decay signal. (The signed run, with 2,000 reps, gives [−0.010, +0.079].)
- Service monitoring ([`monitoring.tf`](../../infra/terraform/monitoring.tf), [`product.tf`](../../infra/terraform/product.tf)):
  - uptime checks on `/health` and the website from 3 US regions every 5 minutes;
  - 6 alert policies: endpoint down, website down, 5xx over 1%, p95 over 2 s, refresh failed, drift found;
  - 2 SLOs over 7 days: 99% of requests not 5xx, 95% within 2 s;
  - one product dashboard (Figure 1).
- Every scoring call, refresh step, deploy, drift check and retrain writes one JSON log line with no personal data (contract D5, #159).
- [`fallback.py`](../monitor/fallback.py) also watches the LLM texts' fallback rate and posts to Slack when a slice is flagged (#177).

![The product dashboard's top row on Dec 3](figures/s6_dashboard_top.png)

*Figure 1. The dashboard on Dec 3: website and scoring up, 2 good refresh runs in the last 26 h, 95.8% of the scoring error budget left, $0.032 per 1,000 scores. Full screen: [`s6_dashboard_full.png`](figures/s6_dashboard_full.png).*

### 5.2 Detecting data shift

- [`drift.py`](../monitor/drift.py) compares recent commits' features with a reference using PSI (10 bins) and Evidently AI's default per-feature tests. Those tests are reimplemented with scipy because Evidently 0.7.23 doesn't import under pandas 3.1.0; `test_drift.py` pins them.
- Features watched: the model's top 5 (`la`, `nf`, `prior_bug_fixes`, `nd`, `ld`).
- Reference: the latest calendar year with settled labels, rolling forward (`deploy.toml [drift]`).
- On real data, before any tuning (Nov 19): 2025–26 against train gave PSI 0.33 on `prior_bug_fixes`; the last 30 days gave 0.28 on `la`.
- In production: the first nightly run (Nov 28) found PSI 0.4616 on `la`, and Cloud Monitoring's drift alert posted to Slack (Figure 5). The drift is real, not planted.

### 5.3 Thresholds

The rule for choosing them was fixed first: stay quiet on validation 2023 and fire on 2025–26. 2024 was never used ([`RESULTS.md`](../monitor/RESULTS.md) §4–7, signed in #176).

| Signal | Signed threshold | False alarms on 2023 (first rule) |
|-|-|-|
| Drift | PSI ≥ 0.25 on any top-5 feature, last 30 days, against the latest settled year | 0 of 12 months (7 of 12) |
| Decay | Newest settled half-year with ≥ 100 positives: paired 95% lower bound below 0 | 0 of 2 (2 of 4 quarters) |
| Share of features drifted | Reported only, never retrains | n/a (11 of 12) |

- Today both fire: PSI 0.347 on `la`, and 2025H1's lower bound is −0.010.
- Risks: the thresholds were picked and scored on the same months, and 0.25 sits close to the validation maximum of 0.229.
- Service alerts page the team but never trigger retraining.

### 5.4 Automated retraining

| Guideline step | Implementation |
|-|-|
| Pull new data | The nightly job pulls Spark commits and Jira tickets and rebuilds the data block and features ([`job.py`](../refresh/job.py), Cloud Scheduler `0 3 * * *` UTC) |
| Retrain | `model.refresh --refit` with the committed hyperparameters: 101 s on Cloud Run |
| Validate | The promotion gate: beat lines × files, stay within 2√2 seed-noise SDs of the champion, pass the bias checks |
| If better, deploy | `model.yml` pushes it to the registry; `deploy.yml` deploys it with smoke test, canary and rollback |
| If not, keep | The gate exits 3, the job logs "not better, kept", nothing is deployed |

Two team decisions:

1. The job stops at the gate. The registry versions models by git SHA and won't take one from a container, so promotion goes through `model.yml` on `main`, which a team member starts after the job's verdict.
2. The retrain switch is off in git (`[retrain] enabled = false`). Every nightly run since Nov 28 logs "retrain due, switch off".

Shown on Cloud Run (Appendix B): T1 drift → refit → gate in 7 m 57 s; T2 a refused refit kept as "not better"; T3 a real failure alerted; T5 `model.yml` → `deploy.yml` in 3 s.

- A refit can't beat the champion yet. New commits only add rows whose labels haven't settled, so the train and validation windows don't move until the snapshot reaches a new year. The refit scores 0.40667, the champion's own score.
- So "a better model gets deployed" is shown in two halves (T1 and T5), not in one run.

### 5.5 Notifications

All go to Slack `#meridian-alerts`; no message names a person.

| Event | Sent by | Status |
|-|-|-|
| New model deployed | `deploy.yml` → [`notify.py`](../notify.py) | Posted (Figure 4) |
| Deploy stopped | `deploy.yml` → `notify.py` | Posted (Figure 2) |
| Canary failed, rolled back | `deploy.yml` → `notify.py` | Posted (Figure 3) |
| Drift found | Cloud Monitoring alert | Posted (Figure 5) |
| Retraining triggered | The refresh job | Built and logged in T1–T3; not yet posted for real, because the switch is off |
| Service down, 5xx, p95, job failed | Cloud Monitoring alerts | Connected to the same channel |

- A broken webhook is logged and never changes an outcome. Anything that looks like an email is replaced with `[removed]`.

| | |
|-|-|
| *Figure 2.* Wrong-score image stopped (run 46192113243) | ![deploy stopped](figures/s7_deploy_stopped.png) |
| *Figure 3.* Slow image: canary failed, rolled back (run 46192460510) | ![canary failed, rolled back](figures/s7_canary_failed.png) |
| *Figure 4.* Normal run: new revision at 100% (run 46192931699) | ![new model deployed](figures/s7_deployed.png) |
| *Figure 5.* Drift found on the nightly refresh | ![drift found](figures/s7_drift_found.png) |

## 6. Code submission

| Guideline item | Files |
|-|-|
| Deployment scripts | [`bootstrap.sh`](../bootstrap.sh), [`deploy.yml`](../../.github/workflows/deploy.yml), [`views.yml`](../../.github/workflows/views.yml), [`champion.py`](../champion.py), [`smoke.py`](../smoke.py), [`canary.py`](../canary.py), [`traffic.py`](../traffic.py), [`serve/`](../serve/) |
| Connection to repository | [`model.yml`](../../.github/workflows/model.yml), `deploy.yml`, [`ci.yml`](../../.github/workflows/ci.yml), [`infra.yml`](../../.github/workflows/infra.yml), [`wif.tf`](../../infra/terraform/wif.tf) |
| Monitoring and retraining | [`monitor/`](../monitor/) (`drift.py`, `decay.py`, `report.py`, `fallback.py`), [`refresh/job.py`](../refresh/job.py), [`notify.py`](../notify.py), [`scheduler.tf`](../../infra/terraform/scheduler.tf) |
| Environment configuration | [`deploy.toml`](../deploy.toml), [`infra/terraform/`](../../infra/terraform/), the Dockerfiles in `serve/`, `refresh/` and `views/`, pinned `requirements.txt` files, [`docker-compose.yaml`](../../Data-Pipeline/docker-compose.yaml) for Airflow |
| Logs and monitoring | `monitoring.tf`, `dashboard.tf`, `product.tf`, `budget.tf`; JSON log lines in `serve/app.py`, `refresh/job.py` and `deploy.yml` |

- Tests in `Model-Deployment/tests/` and `serve/tests/` (263 passing at #198) run in `ci.yml` and on every `deploy.yml` run.

## 7. Video

**Link: [https://drive.google.com/file/d/1AXIzvESzLH6YW0i2SsXpzvMhq31x1O-w/view](https://drive.google.com/file/d/1AXIzvESzLH6YW0i2SsXpzvMhq31x1O-w/view)** · recorded Dec 6, 2026 on a new GCP project.

| Guideline item | In the video |
|-|-|
| Fresh environment | A new project with billing linked and a reset Cloud Shell: an empty home folder, and only Cloud Shell's own Terraform (`/google/bin/terraform`), not the pinned one |
| Setup and dependencies | Tool versions checked; Terraform 1.16.4 installed from the pinned instructions; the repository cloned |
| Automated deployment | `bootstrap.sh <project-id>` end to end (sped up): Terraform, image build and push, revision with no traffic, smoke tests, 100% of traffic |
| Verification | `curl /health` names the champion (HTTP 200); `curl /score` returns risk 0.4947 with a P9 alert; then the website deployed on the same project |
| Monitoring and retraining | On the team project: the dashboard, alerts and logs; `deploy.yml`'s triggers and the T5 run; the nightly scheduler and the `[drift]`/`[decay]` thresholds; the Nov 28 drift (PSI 0.4616) and its Slack alert; T1 and T2, and the retrain switch |

- The sign-in email and billing account ID are blurred.

## 8. Self-assessment

| # | Criterion | Verdict | Why |
|-|-|-|-|
| 1 | Fully automated, no manual steps | Largely met | Terraform, `bootstrap.sh` and `deploy.yml` deploy with no hands. Two deliberate hand-offs: `deploy.yml` is held off during the freeze, and a team member starts `model.yml` after the job's gate verdict |
| 2 | Documentation and replication | Met | §3.4 and DEPLOY.md; the Dec 3 fresh-project run and the video both reach a working `/score` |
| 3 | Edge optimization | n/a | Cloud only |
| 4 | CI/CD on new model versions | Met | `model.yml` → registry → `deploy.yml` in 3 s (T5); keyless sign-in |
| 5 | Logs and monitoring | Met | JSON logs, uptime checks from 3 regions, 6 alerts, 2 SLOs, a dashboard, Slack |
| 6 | Monitoring and retraining | Largely met | Drift and decay checked nightly against validated thresholds; drift → refit → gate shown (T1, T2). A better model's full promotion is shown only in two halves, since none exists yet, and the "retraining triggered" post hasn't gone out for real |
| 7 | Video | Met | §7 |

## Appendix A. Pass bars

Written in [PLAN §6](../PLAN.md) before any run.

| Bar | Result | Status |
|-|-|-|
| `bootstrap.sh` on a fresh project gives a working `/score`; only the login and project id typed | Dec 3: yes, about 28.5 min, given §3.4's prerequisites | Met |
| `/score` = `p9.py` to 1e-9 on 20 commits | Max difference 0.0 | Met |
| No names over 1,000 commits | 0 hits | Met |
| p95 ≤ 2 s warm; cold start ≤ 15 s | 0.333 s; 10.0 s and 14.4 s | Met |
| New champion serving within 15 min of `model.yml` | Trigger in 3 s (T5); a run to 100% in 5 m 59 s | Met in two halves |
| A broken image never takes traffic | 0% traffic; rolled back in 5 s | Met |
| Planted drift crosses the threshold, clean data doesn't | `test_drift.py`; `--simulate` gives PSI ≥ 3 | Met |
| "Not better" keeps the old model; a better one gets deployed | T2; no better model exists | Half met |
| Slack hears all 4 event kinds | 3 of 4 | 3 of 4 |
| New block to monitoring report ≤ 10 min | 7 m 57 s | Met |
| Drift to a registered champion ≤ 15 min | 101 s to the gate (T1); `model.yml` 2 m 26 s (T5) | Met in two halves |
| Cached image build ≤ 3 min | 18–28 s | Met |
| Phase cost under $10 (raised from $5 on Nov 28) | To be read from billing | Pending |

## Appendix B. Integration tests on Cloud Run

Nov 26–27, one-off images from `main` `b24a698` on a branch that was never merged; `main`'s switch stayed off ([RUN-LOG](../refresh/RUN-LOG.md) §15, #179).

| Test | Setup | Time | Result |
|-|-|-|-|
| T1 drift → refit → gate | Switch on; 649 new commits, PSI 0.4401 on `la` | 7 m 57 s | Pass: refit passed the gate, nothing registered |
| T2 not better, kept | Gate made to refuse (`min_lift = 0.5`) | 8 m 39 s | Pass: gate exit 3, champion kept, green |
| T3 a real failure | `until = "nope"` | 2 attempts | Pass: exit 1, alert, red |
| T4 nothing new | T1's image again | 47 s | Pass: exit 0, no alert |
| T5 `model.yml` → `deploy.yml` | `model.yml` started by hand on `main` | 2 m 26 s + 56 s | Pass: `deploy.yml` started 3 s later; champion already served, nothing to deploy |

## Appendix C. Cost

- Budget: $25 for Nov 17 – Dec 31, alerts at 50, 90 and 100% before credits (#240).
- Idle: about $0 for Cloud Run, storage and monitoring. The Airflow VM is about $12 a month on its 4-hour daily window.
- Measured: integration tests about $0.10; a nightly refresh about 2 cents; $0.032 per 1,000 scores at list price.
- The phase's actual spend, and whether a budget alert fired, will be read from the billing page at submission.

## Appendix D. What broke and how it was fixed

- The smoke test compared `/score` with the server's own code, so a scoring bug would have passed. It now compares with the model pipeline (#157).
- A scorer bug that read one feature as 0 (0.48709 vs 0.49469) was caught by the smoke test in a PR dry run; nothing was pushed (#158).
- A crashed retrain would have looked like "not better, kept". Now only the gate's refusal exits 3; anything else alerts (#178).
- A refused refit sent two alerts, and a deterministic failure re-ran the whole job. Fixed in #180.
- The refresh job's first cloud runs: `curl` missing, 5.15 GiB peak over a 4 GiB limit, a cold run over 1 h. Fixed with `curl`, 8 GiB, a 2 h limit and caches kept in GCS (#162, #166).
- The website couldn't call the model because CORS wasn't set on the service. `deploy.yml` now sets it on each deploy (#201).
- A fresh project's first apply failed when the Airflow VM's schedule stopped it at once. `bootstrap.sh` re-applies by itself (#229).

## Appendix E. Limitations and open items

Limitations:

- A refit can't beat the champion until the snapshot reaches a new year (§5.4).
- The registry can't take a refit from the job. Planned: version retrains as `<sha>-<block run_id>` and join the two halves of the loop.
- The cold-start margin is 0.6 s on one revision; one instance stays warm during the expo.
- Alerts and SLOs also count the uptime check and no-traffic revisions, so a failed smoke test on a no-traffic revision can page.
- `prior_bug_fixes` falls year on year (median 12 in 2016, 1 in 2025–26). It isn't yet known whether Spark is maturing or fixes simply haven't been found yet.

Open at submission:

- One real "retraining triggered" Slack post, which needs a manual run with the switch on (§5.5).
- The phase's actual spend from the billing page (Appendix C).

After grading: `terraform apply -var allow_team_destroy=true`, then `terraform destroy`. `meridian-models` is released, not deleted, so phase 2's versions remain.

## Appendix F. Sources

[PLAN](../PLAN.md) · [DEPLOY.md](../DEPLOY.md) · [EXPO.md](../EXPO.md) · [deploy.toml](../deploy.toml) · [Terraform README](../../infra/terraform/README.md) · [drift and decay results](../monitor/RESULTS.md) · [fallback report](../monitor/FALLBACK.md) · [refresh job run log](../refresh/RUN-LOG.md) · [live session run log](../reports/live_session/RUN-LOG.md) · [latency](../reports/serve_latency.json) · [no names](../reports/serve_no_names.json) · [deployment contracts D1–D5](../../docs/deployment/README.md) · [phase 2 report](../../Model-Pipeline/report/REPORT.md) · pull requests #136–#244
