# Meridian phase 3: deployment

Phase 1 built the data and phase 2 the defect-risk model and the product around it, all local or in GitHub Actions, with one cloud piece: the model registry. Phase 3 puts the model on Google Cloud behind an endpoint, deploys it with no hands, watches its data and its service, and retrains when the data moves. Sections follow the course's deployment guideline, in the order of [PLAN §13](../PLAN.md). Every number cites the file or PR it comes from.

**Status of this draft (Nov 28).** The plumbing is built, merged and checked on Cloud Run. The live session that runs the canary and the planted broken image on main's workflow **ran on Nov 28 and passed** ([`reports/live_session/RUN-LOG.md`](../reports/live_session/RUN-LOG.md)). What still waits on it is only its Slack screenshots.

## 1. Overview

The phase 2 champion, a random forest (val 2023 PR-AUC 0.4067; version `85b4684…`, `model.joblib` md5 `2a0c9cc6…`, [phase 2 report §2](../../Model-Pipeline/report/REPORT.md)), now serves at a public Cloud Run endpoint, `meridian-risk`. Around it:

- **Terraform** makes the whole project from `deploy.toml`, the one file every name and threshold lives in (contract D4).
- **`deploy.yml`** pulls the champion from Artifact Registry, checks its md5, builds the image, smoke-tests it on the runner, deploys it as a revision with no traffic, smoke-tests the revision, runs a 10% canary for 3 minutes, then moves 100% and smoke-tests the service. Any failure after traffic moves rolls back to the revision that served before.
- **A daily Cloud Run job**, `meridian-refresh`, pulls new Spark commits, rebuilds the block, checks drift and decay, and, when the switch is on, refits the model and runs the gate.
- **Promotion** goes through `model.yml` on main, which re-runs the gate and pushes to the registry; `deploy.yml` deploys on its success.
- **Cloud Monitoring** checks `/health`, pages on 5xx, latency, job failure and drift, and draws an SLO and cost panel. Alerts go to Slack.

**Results in one place:**

| | Result | Source |
|---|---|---|
| Endpoint correct | 20 val commits as pushes vs `p9.py`: max difference 0.0; by SHA vs the judged score: 1.1e-16 (bar 1e-9) | #148 |
| No names | 1,000 scored commits, every response and log line checked against 9,896 emails, 8,378 person ids, 9,102 name words: 0 hits | `reports/serve_no_names.json`, #159 |
| Latency on Cloud Run | p95 **333 ms** over 200 warm calls, 0 errors (bar 2 s); cold start **10.0 s and 14.4 s** (bar 15 s) | `reports/serve_latency.json`, #170, #175 |
| Real drift | 2025–26 against train: PSI on `prior_bug_fixes` **0.33**; last 30 days against 2024 (signed rule): PSI on `la` **0.347** | `monitor/RESULTS.md` §1 and "The signed thresholds" |
| Thresholds | The rules first written false-alarmed on 7 of 12, 11 of 12 and 2 of 4 val windows; the signed rules fire on 0 of 12 val months and 0 of 2 val half-years | `monitor/RESULTS.md` §4–7, #146, #176 |
| Integration on Cloud Run | T1–T5 pass: drift → refit → gate in **7 m 57 s**; "not better, kept" (gate exit 3); a real failure goes red and alerts; nothing new in 47 s; `deploy.yml` starts 3 s after `model.yml` | `refresh/RUN-LOG.md` §15, #179 |
| Broken image | A planted scorer bug (risk 0.48709 vs 0.49469) failed the smoke test on the runner; nothing was pushed (PR dry run, Nov 25) | #158, Actions run 45541785353 |
| Canary and planted image on main | Live, Nov 28: `wrong-risk` stopped at the revision's smoke test with **0% traffic**; `slow` failed the canary on p95 (**2,660 ms** > 2 s) and **rolled back in 5 s**; a normal run passed the canary (p95 231 ms, 0 errors over 360 calls) and moved to 100%. `/health` answered the champion on 82 of 82 samples | [`reports/live_session/RUN-LOG.md`](../reports/live_session/RUN-LOG.md), #181, #183 |
| Refresh speed | Warm run with new commits **7 m 57 s** on Cloud Run (bar 10 min); a cold first run 1 h 6 min 21 s | `refresh/RUN-LOG.md` §12, §15 |
| Cost | Integration runs about **$0.13**; alerts, dashboard, SLOs, uptime check $0; budget of $25 with alerts at 50, 90, 100% | `refresh/RUN-LOG.md` §15, `infra/terraform/README.md` |

### Architecture

```mermaid
flowchart LR
  gh["GitHub: main"] -->|"model.yml: train, gate, bias, registry push"| reg[("Artifact Registry<br/>meridian-models<br/>champion")]
  gh -->|"model.yml green (workflow_run)"| dep["deploy.yml"]
  reg --> dep
  dep -->|"build, smoke test on runner, no-traffic revision,<br/>smoke test, canary 10% for 3 min, 100%, smoke test"| risk["Cloud Run<br/>meridian-risk<br/>GET /health · POST /score"]
  dep -.->|"any failure after the move"| rb["rollback to the<br/>revision before"]
  caller["a push / curl / the website"] --> risk
  risk --> logs[("Cloud Logging<br/>one D5 line per call")]
  sched["Cloud Scheduler<br/>daily 03:00 UTC (paused)"] --> job["Cloud Run job<br/>meridian-refresh"]
  job -->|"Spark-only update"| blk[("GCS: block, private")]
  job -->|"history.pkl"| cache[("GCS: cache, history/")]
  cache -->|"baked into the image"| dep
  job -->|"D2: drift + decay"| mon[("GCS: monitor reports")]
  job -->|"retrain due, switch on"| refit["model.refresh --refit<br/>stops after the gate"]
  logs --> cm["Cloud Monitoring<br/>uptime, 6 alerts, SLO and cost panel"]
  cm --> slack["Slack #meridian-alerts"]
  dep --> slack
  job --> slack
```

## 2. Cloud, not edge (guideline §2, §4)

**Cloud, on Google Cloud Platform, us-east1.** The model scores pushes to a repository, next to CI, with that repository's history; nothing about it is edge, so guideline §4 doesn't apply ([PLAN §2](../PLAN.md)).

| Service | What runs on it | Why |
|---|---|---|
| Cloud Run service `meridian-risk` | The endpoint | Scales to zero, so idle costs $0. The model is a 5 MB scikit-learn forest: no GPU, no Vertex endpoint |
| Cloud Run job `meridian-refresh` + Cloud Scheduler | The daily refresh | A job costs only while it runs |
| Artifact Registry | `meridian-models` (phase 2's, adopted) and `meridian-images` | Already held the champion |
| Cloud Storage | Block, monitoring reports, cache: three private buckets | The block has real names: never public |
| Cloud Logging and Monitoring | Logs, uptime check, alerts, dashboard, SLOs | Built in, $0 at our volume |
| Compute Engine VM `meridian-airflow` | Phase 1's Airflow, for the full product pipeline and the weekly rebuild | Added Nov 25 (#172) |
| GitHub Actions | Build, deploy, smoke test, canary, rollback | Where CI already was |
| Terraform | All of the above | Deployment isn't a manual process |

Ruled out ([PLAN §2](../PLAN.md)): a Vertex AI endpoint (always on, about $70+ a month, for a 5 MB model), GKE (a cluster to run one container), Cloud Composer ($300–400 a month), Cloud Functions (Cloud Run already runs our container as is).

## 3. The deployment (guideline §3)

### 3.1 The endpoint (S2)

`Model-Deployment/serve/`, standard library only (contract D1, [PLAN §4](../PLAN.md)):

```
GET  /health -> 200 {"ok": true, "model": {"version", "md5"}}
POST /score  {"repo": "apache/spark", "sha": "<a commit in the block>"}
             {"repo": "apache/spark", "numstat": [[added, deleted, "path"], ...], "subject": "...", "author_email_hash": "<sha256>"}
          -> 200 {"risk", "percentile_val", "p9": {"rule", "alert"}, "model": {"version", "md5"}, "features_version"}
             400 bad body · 413 over the size cap · 422 a repo the model wasn't trained on
```

- **One feature path.** A new push goes through `p9.push_features`, the push check's own code, so serving features can't drift from training features (#140).
- **Precomputed history.** A push first replayed all of Spark's history: 1.88 s, close to the 2 s bar. The refresh job now writes `history.pkl` (7.6 MB, keyed by email hash, no email in it), which `deploy.yml` bakes into the image: a push takes **21 ms** in the image (#148, #149).
- **Checks at build and start.** `serve/buildcheck.py` refuses to build unless the baked-in champion is the version and md5 `deploy.yml` checked; the service refuses to start when the feature table's md5 isn't the champion's `features_md5` (#148, #143).
- **Settings** (`deploy.toml [services.risk]`): public, 0–2 instances, 1 CPU, 1 GiB, concurrency 20, 30 s timeout. Public so graders can call it; no names go out, so the only thing to protect is cost.
- **CORS** for the website's origin only; any other origin's preflight gets 403 (#148).

### 3.2 Infrastructure as code (S1)

`infra/terraform/` ([README](../../infra/terraform/README.md)). Every name comes from `deploy.toml` through `deploy_config.py`; a test fails if a `.tf` file types a name or if phase 2's `model.toml` and `model.yml` disagree with it.

- **Applied on the team's project on Nov 19:** 4 imported (phase 2's registry, CI account, Workload Identity pool and provider), 46 added, 1 changed, 0 destroyed; a plan after it showed no changes (#138).
- **No keys.** GitHub signs in through Workload Identity, on this repository's main branch only; the university blocks service-account keys.
- **One account per job**, each granted on the one resource it needs. The deploy account reads only `history/` in the cache bucket, never the block (#153, #155). The service reads no bucket: its champion and `history.pkl` are in its image.
- **A guard** stops any run on the team's project before it deletes CI's sign-in, the registry or a bucket (#161).
- **Budget:** $25 for Nov 17 – Dec 7, alerts at 50, 90 and 100%, counted before credits, since with credits the bill shows $0 and no alert would fire (#138).

### 3.3 Deploy, smoke test, canary and rollback (S3)

`.github/workflows/deploy.yml`. Triggers (#173): a PR (dry run), by hand, `model.yml` finishing green on main (`workflow_run`), and `repository_dispatch` `champion-updated` (D3). An automatic run whose champion already serves ends green after the champion check, with nothing built or sent.

| Step | Where | What stops it |
|---|---|---|
| Champion from the registry pointer, md5 checked | every run | md5 not the record's |
| Build the image (buildx, Actions layer cache) | every run | build check: wrong champion |
| Smoke test on the runner | every run | `/health` must name the champion; `/score` for the smoke SHA must equal the model pipeline's own score within 1e-9 |
| Push; deploy a revision with 0% traffic, tag `c-<sha>` | main | |
| Smoke test the revision through its tag URL | main | same checks; traffic never moves |
| Canary: 10% for 180 s, about 360 calls | main | error rate > 1%, p95 > 2 s, the split never reaching the new model, or a reply from an unknown model (#181) |
| 100%, then smoke test the service URL | main | |
| Rollback | main | any failure after the move: 100% back to the revision before, by name, checked (#157, #181) |

- **The smoke test checks against the model pipeline, not against `serve/`.** Before #157, a bug in the image's scorer would have agreed with itself and passed.
- **The planted broken image** (#183): a by-hand `plant` input breaks `serve/scorer.py` in the run's checkout only. `wrong-risk` (a feature read as 0) must stop at the revision's smoke test with 0% traffic; `slow` (2.5 s a score) passes the smoke test and must fail the canary on p95 and roll back. Planted images and revisions get their own tags, so the champion's image and `c-` tag never move. Locally with Docker: wrong-risk fails smoke (0.4871 vs 0.4947); slow passes smoke (2.59 s) and fails the canary (p95 2628 ms).

### 3.4 The refresh job (S4)

`Model-Deployment/refresh/job.py` in its own image, on Cloud Run with 2 CPUs, 8 GiB and a 2-hour limit ([`refresh/RUN-LOG.md`](../refresh/RUN-LOG.md)):

pull the last block → restore the cache → anything new? → collect, history, scan, resolve, owners, join, graph, validate, publish (Spark only) → `history.pkl` → feature table → D2 report (drift + decay) → push to GCS → retrain step → fallback-rate report → save the cache.

- The clone, Jira pull and SZZ cache are kept in GCS between runs (831.4 MB). A cold first run took **1 h 6 min 21 s** (about 36 min collect, 27.6 min SZZ); a warm run with nothing new **45 s**, with the cache restored in 17 s (RUN-LOG §12–13).
- **End to end, live:** the deploy runs of Nov 25 copied the `history.pkl` that run 9 wrote 3 minutes earlier, so live `/score` (revision `meridian-risk-00003-biw`) serves block `952ff020`'s history (RUN-LOG §13).
- **The schedule is on** since Nov 27 (`deploy.toml [schedule] paused = false`, applied with the Airflow VM, #191): the job runs daily at 03:00 UTC. The first nightly (Nov 28, execution `meridian-refresh-cfk8j`) found new commits and built block `2191749f` in **6 min 2 s**: update 2 min 59 s, drift found (PSI 0.4616 on `la`), retrain due and logged with the switch off (RUN-LOG §16).

### 3.5 Retrain and promotion

- **When:** the D2 report's `retrain` is true when drift or decay crosses its signed threshold (§5).
- **What the job does** (`deploy.toml [retrain]`): `model.refresh --refit` on the new block, stopped after the gate (`until = "gate"`). **The switch is off in git** (`enabled = false`) until the team turns it on; off, the job logs "retrain due" and does nothing else (#169).
- **Why the job stops at the gate:** the registry versions a model by its git SHA and refuses to push from an image, so a refit can't be registered from the job (RUN-LOG §14). Decided Nov 27: **promotion goes through `model.yml` on main**, which runs the same gate and the registry's 2-SD rule; the job sends no D3 dispatch (RUN-LOG §15).
- **Exit codes** (#178): the gate exits 3 when it refuses a candidate, 1 when it can't read its inputs. The job treats 3 as "not better, kept" (green, a warning), 99 as "nothing new", and anything else as a failure that alerts.

### 3.6 Notifications (S7)

| Message | Sent by | Live status |
|---|---|---|
| New model deployed · deploy stopped · rolled back · rollback failed · canary failed | `deploy.yml` → `notify.py` → `alert.py` (#168, #181) | Sent for real in the live session (Nov 28): deploy stopped, canary failed and rolled back, deployed (figures 1–3 below) |
| Retrain triggered: not better, kept / refit passed gate / promoted | the refresh job (#174) | In T1–T3 **logged, not posted** (RUN-LOG §15). `MERIDIAN_SLACK_WEBHOOK` attached Nov 27, and the job's image carries the one-voice and retry fixes since Nov 28 (#180, RUN-LOG §16). With the switch off, the job posts only on a failure, so no message yet. TODO(S4 refresh): one real message, from a by-hand run with the switch on |
| Drift found: retrain due | Cloud Monitoring's log-based alert on the job's D5 line (#160) | `#meridian-alerts` connected Nov 24 (#171). Fired for real on the nightly refresh of block `2191749f1ff8d2ad` (PSI 0.4616 on `la`; figure 4) |
| 5xx, p95, `/health`, job failed | Cloud Monitoring (#160) | Same channel. TODO(S6 monitoring): one fired alert, screenshot |

Slack never changes an outcome: the step is `continue-on-error`, a broken webhook is only logged, and anything that looks like an email is replaced with `[removed]` (#168). The job's own drift message is off (`slack_drift = false`), so drift posts once (#178). After T2 and T3, the retrain subprocess runs without the alert secrets, so the gate's own alert doesn't post next to the job's, and on Cloud Run only the last retry alerts (#180).

The messages as Slack showed them (the apps' names only; no person is in any message):

| | |
|---|---|
| 1. The planted `wrong-risk` image, stopped at the revision's smoke test (run 46192113243) | ![deploy stopped](figures/s7_deploy_stopped.png) |
| 2. The planted `slow` image: the canary failed on p95 and rolled back (run 46192460510) | ![canary failed, rolled back](figures/s7_canary_failed.png) |
| 3. The normal run: 00009-rog serves 100% (run 46192931699) | ![new model deployed](figures/s7_deployed.png) |
| 4. Drift on the nightly refresh, Cloud Monitoring's alert (block `2191749f1ff8d2ad`) | ![drift found](figures/s7_drift_found.png) |

## 4. Contracts carried into serving (D1–D5)

Fixed on day 1 so no step waited on another's code ([`docs/deployment/README.md`](../../docs/deployment/README.md), moved there from `packets/` with #184). Phase 2's contracts still hold underneath: features through the same code as training, md5-checked tables and models, no people in any output.

| Contract | What it fixes | How it's held |
|---|---|---|
| **D1** the endpoint | `/health`, `/score`'s request and response, its error codes | Serve tests; `smoke.py` calls it on every deploy |
| **D2** the monitoring report | `run_id`, `at`, `n_new`, `drift`, `decay`, `retrain` (plus `why`, `simulated`, `thresholds`) | `test_report.py` pins every field the job reads (#152) |
| **D3** retrain → deploy | `repository_dispatch` `champion-updated` with `{version, md5, reason, report}`, sent only on a promotion | `deploy.yml` refuses a payload that isn't the registry pointer's champion (#173). Not sent by the job: promotion goes through `model.yml` (§3.5) |
| **D4** names and config | `deploy.toml`: every name, threshold, schedule, budget | `test_deploy_config.py`; no `.tf` file or workflow types a name |
| **D5** log lines | one JSON line per event: `score`, `refresh`, `deploy`, `drift`, `retrain`; never an email, a name or a person id | The 4 log-based metrics and the drift alert read them (#171); the no-names test reads them (#159) |

The model contract carried from phase 2: the champion's version and md5 are checked when `deploy.yml` stages it, when the image builds and when the service starts, and `/health` reports them; the feature table's md5 must be the champion's `features_md5` or the service won't start.

## 5. Monitoring (guideline §5)

Labels arrive late: a commit counts as bug-inducing only once a fix blames it, up to 365 days later. So drift is the early signal, and decay is measured only on windows whose labels have settled ([PLAN §5](../PLAN.md)).

### 5.1 Drift on the real data, recorded before any tuning (Nov 19)

`python -m monitor.drift` on block `c5118b019d642a9b` ([`monitor/RESULTS.md` §1](../monitor/RESULTS.md)). Evidently 0.7.23 doesn't import under the pinned pandas 3.1.0, so `drift.py` reimplements its default stattests with scipy; PSI uses 10 decile bins.

| Current, against train (26,050 rows) | Rows | PSI on a top-5 feature (≥ 0.2) | Features drifted | Retrain, as first written |
|---|---|---|---|---|
| 2025–26, all | 7,238 | `prior_bug_fixes` **0.33** (median 5 → 1) | 8 of 16 (50%) | yes |
| Last 30 days, Sep 1 – Oct 1 2026 | 454 | `la` 0.28 (median 29 → 78.5), `prior_bug_fixes` 0.22 | 62% | yes |
| 2025–26, `--simulate` (every commit 10× larger) | 7,238 | all five | 75% | yes |

**The trigger for the demo is real drift**, not a planted one. `--simulate` stays for the test and the "not better, kept" branch.

### 5.2 The thresholds, checked on val 2023 and signed (Nov 21–25)

The same rules fired on val 2023, the year the model beats lines × files by +0.088 PR-AUC, so they were checked on real data before use. The rule for judging a rule was fixed first: quiet on val 2023, firing on 2025–26; nothing judged on test 2024 ([`RESULTS.md` §4–7](../monitor/RESULTS.md), #146).

| Rule | As first written | False alarms on val 2023 | Signed (in `deploy.toml`, #176) | On val 2023 |
|---|---|---|---|---|
| Drift | PSI ≥ 0.2 on a top-5 feature, against train | **7 of 12 months** | PSI ≥ 0.25 on a top-5 feature, last 30 days, against the latest year with settled labels | **0 of 12** |
| Dataset drift | ≥ 50% of features drifted retrains | **11 of 12 months** | Reported only, never a retrain | n/a |
| Decay | Newest quarter, paired lower bound < 0 | **2 of 4 quarters** | Newest half-year with ≥ 100 positives, paired lower bound vs lines × files < 0 | **0 of 2** |
| PR-AUC drop | > 0.05 under the last window | 1 of 3 | Removed: PR-AUC falls with the positive rate, and the paired comparison already carries it | n/a |

- The PSI false alarms were all `prior_bug_fixes`, up to 0.55. Raising the threshold against train doesn't help (5 of 12 even at 0.3): a 2015–22 pool is too old to be "normal" for 2023.
- **Today, under the signed rules, retraining is due on both signals** (`monitor/reports/d2_c5118_signed.json`):

| Signal | Window | Result |
|---|---|---|
| Drift | 454 commits, Sep 1 – Oct 1 2026, against 2024's 3,762 | PSI on `la` **0.347** ≥ 0.25 (62% drifted, reported only) |
| Decay | 2025H1, 103 positives | model − lines × files **[−0.010, +0.079]**: the lower bound is below 0 |

- **Risks, stated at sign-off:** the signed rules were picked on the same val months they're scored on (0.25 against a val maximum of 0.229 is a small margin); 100 positives a half-year is about 1,600 commits at 2025's 6% rate, so a half may be skipped; a latest-year reference follows slow drift, with decay as the backstop.
- **Open on the data side:** `prior_bug_fixes` falls year on year (median 12 in 2016, 1 in 2025–26). Whether that's Spark maturing or fixes not yet found at the snapshot is open, and stays listed as open for this phase: settling it needs each year's count re-read at a later snapshot, which the nightly blocks will give after the expo.

### 5.3 Decay on settled windows

| Half-year | Positives | Positive rate | PR-AUC | Model − lines × files [95%] |
|---|---|---|---|---|
| 2023H1 | 255 | 13.1% | 0.439 | +0.104 [+0.063, +0.141] |
| 2023H2 | 231 | 10.7% | 0.380 | +0.068 [+0.029, +0.102] |
| 2025H1 | 103 | 6.5% | 0.213 | +0.032 [**−0.016**, +0.083] |

Source: `RESULTS.md` §6 (1,000 bootstrap reps). The signed run uses model.toml's 2,000 reps at seed 1 and gives [−0.010, +0.079]. 2025's PR-AUC is low mostly because the base rate halved (lines × files falls the same way, 0.309 → 0.168, `RESULTS.md` §5); the paired comparison is what says the model's edge is no longer clear of 0.

### 5.4 Service monitoring, SLOs and cost panel (S6)

`infra/terraform/monitoring.tf` and `dashboard.tf`, applied Nov 24 (#160, #171):

- **Uptime checks** on `/health` and on the website's `/api/home` from 3 US regions every 5 minutes (about 52,000 checks a month, of 1 million free).
- **6 alerts:** `/health` failing from 2+ regions; the website's `/api/home` failing from 2+ regions; 5xx above 1% over 10 minutes; p95 above 2 s over 10 minutes; a refresh execution failing; drift found (log-based, on the job's D5 line). An alert closes within 30 minutes once its data stops, so the next failure pages again.
- **SLO and cost panel**, the dashboard's top row over 7 days: error budget (99% of requests not 5xx), latency budget (95% within 2 s), cost per 1,000 scores at us-east1 list prices before the free tier, scores answered. Below it: latency p50/p95 against 2 s, cold starts against 15 s, instances against the max of 2, scores per hour by model version (a canary shows two), refresh runs by outcome, drift checks by verdict.
- **Known limits:** the 5xx and p95 alerts and both SLOs also count the uptime check's `/health` calls and revisions with no traffic, since Cloud Run's metrics can't tell paths apart; a failed smoke test on a no-traffic revision can page. Until real traffic comes, cost per 1,000 scores reads high, because the uptime checks' cost is spread over very few scores (#171).
- **Since #219, one dashboard:** "Meridian: the whole product" (`product.tf`); the S6 dashboard described above was deleted. The product dashboard's top row on Dec 3 is below, and its first screen in full is [`figures/s6_dashboard_full.png`](figures/s6_dashboard_full.png).

![The product dashboard's top row on Dec 3](figures/s6_dashboard_top.png)

Website and scoring up (100% of regions passing), 2 good refresh runs in the last 26 h, 95.8% of the scoring error budget left over 7 days, and $0.032 per 1,000 scores at list price. The drift tile and chart are empty in it because the job still ran its Nov 28 image. Since a by-hand run on Dec 3 at 19:33 UTC, on an image with #219's `job.py` (`refresh:c9479c1ea26f`), the tile reads 0.5 (`la`, PSI 0.491) and the chart draws a line per top feature.

### 5.5 The agents' fallback rate, on every refresh (S10, loop ↻4)

`monitor/fallback.py` runs phase 2's LLM bias rule (judged at N ≥ 30, flagged when the whole Wilson interval is more than 0.10 above overall) on each refresh, and posts to Slack on an open flag ([`monitor/FALLBACK.md`](../monitor/FALLBACK.md), #177).

| Data | LLM texts | Fell back | Flagged | Posts |
|---|---|---|---|---|
| Nov 14's live calls | 224 | 19 (0.085) | none | no |
| Block `70dd1dab…`, the writer with no LLM | 156 | 0 | none | no |
| The `#6921` bug, replayed: 41 of 68 | 204 | 41 (0.201) | yes | yes |

The bug a person found by reading the fallback rate in phase 2 would now post on its own. Limits: the rule misses small slices (19 of 20 walk texts fell back on Nov 14, but N = 20 isn't judged); and in the job the writer has no LLM, so a Spark-only block's new facts mostly miss the cache and the report will often say "no LLM texts".

## 6. Integration tests on Cloud Run (T1–T5, Nov 26–27)

Run from one-off images built from main `b24a698` on a branch that was never merged; main's switch stayed off. Source: [`refresh/RUN-LOG.md` §15](../refresh/RUN-LOG.md), #179.

| Test | What | Time | Result |
|---|---|---|---|
| **T1** drift → refit → gate | `[retrain] enabled = true`; 649 new commits, PSI 0.4401 on `la` | **7 m 57 s** (refit 101 s) | **PASS.** "Refit passed gate; stopped there, nothing registered." One "retrain triggered" message, no duplicate drift message |
| **T4** nothing new | the T1 image again | **47 s** | **PASS.** Exit 0, no alert |
| **T2** not better, kept | gate made to refuse (`min_lift = 0.5`) | **8 m 39 s** | **PASS.** Gate exit 3; "not better, kept: the gate refused the refit, the champion stays"; green |
| **T3** a real failure | `until = "nope"` | 2 attempts | **PASS.** Exit 1, "refresh job failed at retrain", never "not better"; red |
| **T5** `model.yml` → `deploy.yml` | `model.yml` by hand on main | `model.yml` 2 m 26 s; `deploy.yml` started **3 s** later, green in **56 s** | **PASS.** Champion unchanged, so "already serves, nothing to deploy": no build, push, traffic move or Slack. `/health` still `85b4684`, `00003-biw` at 100% |

- **Cost:** about 1,960 s of job time at 2 vCPU and 8 GiB, **about $0.13** at list prices, before the free tier.
- **Afterwards** the job went back to main's image with the switch off; a confirmation run took 50 s ("nothing new").
- **Findings, both fixed in #180:** with Slack connected, a refused refit would also have posted the gate's own ERROR next to the warning (T2); and `max_retries = 1` reran the whole job on a deterministic failure, so it alerted twice and published a block on each attempt (T3).
- **Not proven by T1–T5:** messages actually delivered to Slack (they were logged: no webhook on the job), and a promotion that moves traffic. For the expo, T1/T2 and T5 are shown as the two halves of the loop.

## 7. Latency and cold start (S2)

`serve/latency.py` against the live service, Nov 25, champion `85b4684…` ([`reports/serve_latency.json`](../reports/serve_latency.json), #170, #175):

| | p50 | p95 | max | Bar |
|---|---:|---:|---:|---|
| 200 warm calls, 0 errors | 0.220 s | **0.333 s** | 0.841 s | p95 ≤ 2 s |
| by SHA | 0.209 s | 0.324 s | | |
| as a push | 0.292 s | 0.335 s | | |

| Cold start (Cloud Run's startup events) | To ready | App load | First score | Total | Bar |
|---|---:|---:|---:|---:|---|
| `meridian-risk-00002-jow` | 9.8 s | 8.7 s | 0.20 s | **10.0 s** | ≤ 15 s |
| `meridian-risk-00003-biw` (live) | 14.1 s | 13.0 s | 0.21 s | **14.4 s** | ≤ 15 s |

Both under the bar, but 00003 has 0.6 s of margin: the app loads about 10× slower than locally (1.3 s), on 1 vCPU with image layers fetched on first read. The uptime check keeps an instance warm, so an idle wait never gives a cold start; the cold starts were read from Cloud Run's own startup events. For the expo, one instance stays warm from the evening of Dec 7 ([PLAN §16](../PLAN.md)). TODO(S2 serve): if a later image pushes the cold start over 15 s, time each load step in the start line.

## 8. Speed-ups (S10)

| Stage | Before | After | Bar | Source |
|---|---|---|---|---|
| Data refresh | phase 1's full update 480 s | warm run with new commits **7 m 57 s** on Cloud Run (269 s locally); nothing new 45 s | ≤ 10 min | RUN-LOG §10, §13, §15 |
| Push scoring | 1.88 s (replays Spark's history) | 21 ms (precomputed `history.pkl`) | p95 ≤ 2 s | #140, #148 |
| Retrain | full Optuna search 27.7 min | refit with the committed parameters: 101 s to the gate (T1) | ≤ 15 min to a new champion | RUN-LOG §15 |
| Image build | every new champion reinstalled all packages (build ARGs before `pip install`) | locally 67 s cold, **3 s** after a `serve/` change | ≤ 3 min cached | #182 |
| Deploy | | by hand on main: image built in **18–28 s** on Actions with 12 steps cached (62 s with none); click to 100% traffic, service checked, **5 m 59 s** (3 min of it the canary). "Serving after `model.yml`" comes only with a new champion | ≤ 15 min | #182, [`reports/live_session/RUN-LOG.md`](../reports/live_session/RUN-LOG.md) |
| Agents' fallback rate | read by a person | checked on every refresh, posted on a flag | | #177 |
| Auditor and walk-v1 | 0 live matches | TODO(S1 infra, C4): replay matches and an Elo for every policy | an Elo on day 1 | PLAN §15 |

## 9. Cost

- **The bar:** under $10 for the phase (it was $5 when the plan was written; raised on Nov 28 for the Airflow VM and the expo's warm instances), budget alerts at 50, 90 and 100% of $25 ([PLAN §6](../PLAN.md), `deploy.toml [budget]`).
- **Idle costs $0:** the service bills only while a request runs, so the instance the uptime check keeps warm costs nothing; the buckets keep no soft-deleted copies; alerts, uptime check, dashboard, SLOs and log-based metrics are free at our volume ([`infra/terraform/README.md`](../../infra/terraform/README.md)).
- **Measured runs:** the integration runs about $0.13 (RUN-LOG §15); the refresh job about 1 cent a run at 8 GiB (`deploy.toml [jobs.refresh]`).
- **The Airflow VM** is the one thing billed while idle: about $12 a month running about 4.25 h a day, **~$5 for the rest of the phase**. It was added after the first $5 bar was set and approved on Nov 25 (README "Cost").
- TODO(S1 infra): the actual spend for Nov 17 – Dec 7 from the billing page (before credits), whether any budget alert fired, and whether the Airflow VM was applied and is running. Until then the cost bar is **not yet judged**.

## 10. Pass bars ([PLAN §6](../PLAN.md)), written before the run

| What | Bar | Result | Status |
|---|---|---|---|
| From zero | `bootstrap.sh` on a fresh project and machine gives a working `/score`, no manual step but the login and project id | `bootstrap.sh` and `DEPLOY.md` are being written (S8). The Terraform makes everything on a fresh project with no imports | **Open.** TODO(S8 replication): a fresh-project run by a teammate who didn't build it, before Dec 2 |
| Endpoint correct | `/score` = `p9.py` for 20 val commits, to 1e-9 | max difference 0.0; by SHA 1.1e-16 (#148). Every deploy re-checks one SHA to 1e-9 against the model pipeline | **Met** |
| No names | none in any response or log line over 1,000 scored commits | 0 hits (`serve_no_names.json`, #159) | **Met** |
| Latency | p95 ≤ 2 s warm, cold start ≤ 15 s | p95 0.333 s; cold 10.0 s and 14.4 s (§7) | **Met** (cold start with 0.6 s margin) |
| Deploy | a new champion serving within 15 min of `model.yml` on main, no hands | `deploy.yml` starts 3 s after `model.yml` (T5). A by-hand run on main serves 100% in 5 m 59 s, canary included (live session, Nov 28). No new champion has been deployed by the trigger: none exists (§12) | **Met in two halves**: the trigger (3 s) and a deploy (6 min) measured apart; together well under 15 min |
| Rollback | a planted broken image never takes traffic; the old revision keeps serving | On a PR (dry run, Nov 25): the smoke test stopped it on the runner, nothing pushed (run 45541785353). On main, live (Nov 28): `wrong-risk` stopped at the revision's smoke test with 0% traffic (run 46192113243); `slow` failed the canary and rolled back in 5 s (run 46192460510). The champion answered every `/health` sample | **Met** |
| Drift | a planted shift crosses the threshold, a clean week doesn't | `test_drift.py`: a planted shift flags, a clean sample doesn't; `--simulate` gives PSI ≥ 3 on `la`, `nf`, `nd`, `ld` | **Met** |
| Retrain | drift → retrain → "not better" keeps the old model; a better model gets deployed | "Not better, kept": T2. Refit to the gate: T1. A better model: none exists to deploy (§12) | **Half met.** The "better model deployed" half is open (§3.5) |
| Alerts | Slack hears: retrain triggered, new model deployed, deploy rolled back, drift found | Posted for real: new model deployed, deploy stopped, canary failed and rolled back (live session, Nov 28) and drift found (nightly, block `2191749f`); screenshots in §3.6. Retrain triggered: built and tested (#174), logged only in T1–T3, no real post yet | **Met for 3 of 4.** Retrain triggered waits on one by-hand run with the switch on (TODO(S4 refresh), §3.6) |
| Cost | under $10; budget alerts at 50, 90, 100% of $25 | budget applied Nov 19; spend not yet read | **Pending.** TODO(S1 infra), §9 |
| Refresh speed | new block to monitoring report ≤ 10 min | 7 m 57 s warm with new commits (T1) | **Met** (warm; a cold first run is 1 h 6 min, once) |
| Retrain speed | drift found to a new champion in the registry ≤ 15 min | Two halves, each measured: drift found to the gate's verdict in the job, 101 s (T1); `model.yml` on main to the registry, 2 m 26 s (T5). Together about 4 min of machine time. Between them a person starts `model.yml` (decided Nov 27, §3.5), so it's never one timed run | **Met in two halves**, with the hand-off between them not timed |
| Deploy speed | build ≤ 3 min cached; serving ≤ 15 min after `model.yml` | build 18–28 s cached on Actions (#182); by hand, click to serving 5 m 59 s; after `model.yml`, see Deploy above | **Met** (build); serving after `model.yml` met in two halves |
| Loops turning | replay matches give every policy and walk-v1 an Elo on day 1; the fallback report runs on every refresh | fallback report: built and in the job (#177). Replay matches: no evidence yet | **Half met.** TODO(S1 infra, C4) |

## 11. What broke and how it was fixed

| What broke | How it showed | Fix | Source |
|---|---|---|---|
| The fact gate read GitHub fix keys (`#6921`) as numbers | 41 of 68 consumer texts fell back; found by a person reading the fallback rate | A `#N` key is checked as a ticket: 41 → 0, 200 of 200 planted errors still caught. Phase 3 now finds such a slice on every refresh | Phase 2 #122; #177 |
| A broken image's scorer would have agreed with itself | The smoke test compared `/score` with `serve/`'s own code | The expected risk now comes from the model pipeline; a test fails if the expected risk is computed through `serve` | #157 |
| A quiet scorer bug (a feature read as 0) | `/health` right, build check passes, only `/score` wrong: 0.48709 vs 0.49469 | Caught by the smoke test on the runner; nothing pushed | #158 (planted, never merged), run 45541785353 |
| Every retrain failure looked like "not better, kept" | A crash, an out-of-memory kill or a missing file would have shown green with no alert | Gate exits 3 only on a refusal; the job alerts on anything else | #178; T2, T3 |
| A negative `Content-Length` | `-1` read to the end: 20 MB taken in with no answer | Refused with 400; tested with a raw request | #143 |
| The 413 test flaked on Windows | About 1 run in 3: Windows reset the connection on a client still sending | Drain up to 4× the cap before answering | #143 |
| CI broke when two PRs met | After #138 and #139 merged, the infra job ran `test_drift.py` in a bare Python without numpy or scipy | Each test runs in the job that has its dependencies | #142 |
| Every new champion rebuilt the image's packages | The model's build ARGs came before `pip install`, so each new version was a cache miss | ARGs moved after it: 67 s cold, 3 s cached | #182 |
| The refresh job's first cloud runs | `curl` missing in the image; 5.15 GiB peak over 4 GiB; a cold run didn't fit in 1 h | `curl` added; 8 GiB; 2 h limit; caches kept in GCS | RUN-LOG §9–11, #162, #166 |
| The drift and decay rules as written | False alarms on val 2023: 7 of 12, 11 of 12 and 2 of 4 windows | Signed rules: 0 false alarms on val | #146, #176 |
| Unsafe LLM text passed the gate | A link, a shell command or the prompt repeated back shipped as LLM text | Always a miss; none of 1,366 cached replies trips it | #165 |

## 12. Limitations, and what comes after the expo

- **A refit can't beat the champion yet.** New commits only add rows whose labels haven't settled, and train 2015–2022 / val 2023 don't move until the snapshot crosses into a new year. Drift fires every day, but a retrain has nothing new to learn from: the refit scores 0.40667, the champion's own (RUN-LOG §14).
- **The registry can't take a refit from the job.** It versions models by git SHA and refuses to push from an image. After the expo: version retrains as `<sha>-<block run_id>` and join the two halves (RUN-LOG §15).
- **Not yet shown live:** a promotion that moves traffic, the canary, the planted image on main, and Slack delivery from the job and from `deploy.yml`.
- **Cold start margin** is 0.6 s on the live revision (§7).
- **Alerts and SLOs count the uptime check and no-traffic revisions** (§5.4).
- **The request size cap** was 256 KB in `serve/app.py` while `deploy.toml [services.risk] max_request_kb` said 1024. Settled Dec 1: `deploy.toml` now says 256, the cap the live service enforces, and `test_deploy_config` fails if the two differ. Serving didn't change.
- **CORS isn't wired.** `serve/app.py` reads `MERIDIAN_CORS_ORIGINS`, but neither `run.tf` nor `deploy.yml` sets it, so the website's browser call to `/score` was refused (403 on the preflight, checked Nov 28; [`EXPO.md`](../EXPO.md), #186). Wired Dec 1: `deploy.yml` reads `meridian-views`' URLs from Cloud Run (`traffic.py urls`) and sets them as `MERIDIAN_CORS_ORIGINS` on each new revision, and `views.yml` builds the site with the risk service's URL (`VITE_RISK_URL`; before, it called `/risk`, which only Vite's dev server proxies). It takes effect on the first by-hand `deploy.yml` run after `meridian-views` exists. TODO(S3 deploy): that run, then the `curl -X OPTIONS` check in EXPO.md.
- **The fallback report** misses slices under 30 texts and, with no LLM in the job, often has nothing to judge (§5.5).
- **The hosted Airflow** isn't triggered by pushes, and copying its full block to `product/` is the next step (README "Airflow").
- **Carried from phase 2** ([PLAN §14](../PLAN.md)): C2 (the gate rejects 14 correct line lists) moves after the expo; C5 (policy writer) and C6 (package diffs at 73.2%) are not this phase; C4 (live matches) waits on the views being public. TODO(S9 views / S11 website): state whether `meridian-views` and the website are live, and whether the no-names test on their pages passed.
- **After grading:** `terraform apply -var allow_team_destroy=true`, then `terraform destroy`; `meridian-models` is released, not deleted, so phase 2's versions stay (README "Tear it down").

## 13. How to reproduce

- **From zero:** [`Model-Deployment/DEPLOY.md`](../DEPLOY.md) and `bootstrap.sh <project-id>` (S8, being written now; this link works once that PR merges). Cloud Shell no longer ships Terraform since June 20, 2026; the [Terraform README](../../infra/terraform/README.md) has a pinned, checksummed install.
- **The infrastructure:** [`infra/terraform/README.md`](../../infra/terraform/README.md), "Run it".
- **Call the endpoint:** `curl -s -X POST "$(terraform -chdir=infra/terraform output -raw risk_url)/score" -H 'Content-Type: application/json' -d '{"repo": "apache/spark", "sha": "3d819389819557523f373c192f88a594b665734d"}'` should give risk `0.4946872061692944`, the smoke SHA's judged score (`deploy.toml [smoke]`, #148).
- **Monitoring, locally** (from `Model-Deployment/`): `python -m monitor.report --out r.json` (the D2 report), `python -m monitor.check_thresholds` (§5.2's tables, about 10 s), `python -m monitor.fallback`.
- **Deploy:** Actions → deploy → Run workflow on main; `plant` = `wrong-risk` or `slow` for the planted tests.
- **Tests:** `Model-Deployment/tests` (229 OK at #183) and `serve/tests`.
- TODO(S8 replication): the video link (5–10 minutes, fresh Cloud Shell, zero to `/score`, then drift → retrain → "kept").

## 14. Guideline coverage

| Guideline | Item | Where | Code | Status |
|---|---|---|---|---|
| §2 | Cloud or edge, provider, service | §2 | `infra/terraform/` | ✅ GCP Cloud Run service and job |
| §3.1 | Deployment service and configuration | §3.1, §3.2 | `deploy.toml`, `infra/terraform/run.tf` | ✅ |
| §3.2 | Automated: pull the latest model, deploy, monitor, log | §3.3, §5.4 | `deploy.yml`, `champion.py`, `monitoring.tf` | ✅ built; live canary pending |
| §3.3 | Repository connected, redeploy on a new model version | §3.3 | `deploy.yml` on `model.yml` success and D3 | ✅ trigger shown (T5) |
| §3.4 | Replication: setup, scripts, verifying the endpoint | §13 | `DEPLOY.md`, `bootstrap.sh` | ⏳ S8 |
| §4 | Edge | §2 | | n/a: cloud only |
| §5.1 | Monitor decay and data shift over time | §5.1, §5.3 | `monitor/drift.py`, `monitor/decay.py` | ✅ |
| §5.2 | Data shift against training data | §5.1, §5.2 | `monitor/drift.py` | ✅ PSI and Evidently's stattests |
| §5.3 | Thresholds that trigger retraining | §5.2 | `deploy.toml [drift]`, `[decay]` | ✅ checked on val, signed |
| §5.4 | Retrain automatically, deploy only if better | §3.5, §6 | `refresh/job.py`, `model.refresh`, `model.yml`, `deploy.yml` | ◐ refit and gate in the job (T1, T2); promotion through `model.yml` |
| §5.5 | Notify on retraining and deployment | §3.6 | `notify.py`, `refresh/job.py`, `monitoring.tf` | ⏳ built; screenshots pending |
| §6.1–6.5 | Scripts, repo, monitoring code, environment config, logs | throughout | `Model-Deployment/`, `infra/terraform/`, D5 lines | ✅ |
| §7 | Video, fresh environment, 5–10 minutes | §13 | | ⏳ S8 |
| §8 | Evaluation | §10 | | see the pass bars |

## 15. The ML Expo (Tue Dec 8)

The expo asks for working systems, not slides ([PLAN §16](../PLAN.md)). The runbook is [`Model-Deployment/EXPO.md`](../EXPO.md), on #186 (open, with the website; branch `s11-site`). What a visitor sees, per that runbook:

- **The website**, served by `meridian-views` on Cloud Run from the real block `c5118b019d642a9b`: Home, Retirements, the migration, My team, Check a push. No person's name renders, checked by a test that renders every page (S9).
- **A stalled team:** `django-oscar/django-oscar` on `url`, 247 call sites unchanged since Dec 2019, with the auditor's ranked reasons. The real block has no `blocked_by` rows, so a team waiting on another team's code is shown only from the fixture `acme/shop`, under an "Example data" banner.
- **Score a push:** the live `/score`, its risk and percentile on val; P9 alerts on lines × files, not on the model (phase 2 §10).
- **The system, live:** the dashboard's SLO and cost panel, the last deploy's summary with its canary and rollback, Slack, and the drift story (`prior_bug_fixes`, PSI 0.33 → retrain → the gate keeps the old model).
- **What broke, and how we fixed it:** a board on Home, from §11.

Still to do before the expo, per the runbook: `meridian-views` applied (its Terraform, `infra/terraform/views.tf`, is in since Dec 1; S1 infra) and deployed (`views.yml` by hand; S3 deploy), the CORS deploy (§12), one warm instance of each service from the evening of Dec 7, the video and two rehearsals. TODO(S11 website): once #186 merges, confirm the website URL and add a screenshot of Home to `figures/`.

## Sources

[PLAN](../PLAN.md) · [deploy.toml](../deploy.toml) · [Terraform README](../../infra/terraform/README.md) · [drift and decay results](../monitor/RESULTS.md) · [fallback report](../monitor/FALLBACK.md) · [refresh job run log](../refresh/RUN-LOG.md) · [latency](../reports/serve_latency.json) · [no names](../reports/serve_no_names.json) · [deploy.yml](../../.github/workflows/deploy.yml) · [model.yml](../../.github/workflows/model.yml) · [expo runbook](../EXPO.md) (#186) · [phase 2 report](../../Model-Pipeline/report/REPORT.md) · PRs #136–#183
