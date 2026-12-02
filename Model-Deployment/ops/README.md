# The on-call console

One page for the engineers who keep Meridian up: is every part working, for every client, and if not, **where and what**. It runs on your laptop, is private to it, and is what we show at the expo to explain the system from the on-call side.

```bash
# from the repo root, in the Data-Pipeline environment (the pipeline grid imports meridian.views)
python Model-Deployment/ops/console.py --block out/c5118b019d642a9b/meridian.sqlite
# open http://127.0.0.1:8090/
```

Without `--block`, everything works except the Data pipeline tab, which says how to give one. The block is the one the website serves (`deploy.toml [services.views] run_id`). Rebuild it with `python -m meridian.writer --run-id <run_id>` from its `out/<run_id>/*.jsonl` (Data-Pipeline/README.md).

| Option | Default |
|---|---|
| `--port` | 8090 |
| `--block`, `--run-id` | none; `[services.views] run_id` |
| `--views-url`, `--risk-url` | Cloud Run's fixed URLs from `deploy.toml`: `https://<service>-<project number>.<region>.run.app` |

## Why it exists

Meridian is a website (`meridian-views`), a scoring service (`meridian-risk`), a data pipeline that builds the block the website reads, a nightly refresh with drift checks, and GitHub Actions that test, train, check Terraform and deploy. When something breaks, the first question is always *is it up, and if not, where and what?* Answering it used to mean five places. This answers it on one page.

It doesn't replace Cloud Monitoring. The two Cloud Monitoring dashboards (S6's SLOs and cost in `dashboard.tf`, the product dashboard in `product.tf`) keep history and their alert policies page Slack. This console has no history beyond the open page and sends no alerts. Use Slack and Cloud Monitoring to be told, and this to see where.

## How to read it

Start on **Overview**. If the banner is green, you're done. Otherwise click the tile or the "Needs attention" line: it opens the tab with the detail. Each tab's dot is its worst state. The tab is in the link (`#data`), and the client picker and light/dark apply to every tab.

| Tab | Answers | From |
|---|---|---|
| Overview | 9 checks: website, risk service, scoring (and whether CORS lets the website in), same model everywhere, deploys, nightly refresh, drift, data pipeline, GitHub pipelines | all of the below |
| Clients | per client (a repository's GitHub organisation: 19 in block `c5118b01`, 22 repositories), is its home page up and fast, how much retiring-API code is left, how active its code is | the live website |
| Data pipeline | every client × every step (collect, tickets, bug history, owners, scan, resolve, join, graph): what the step left, and the problems with their file and error. Grey: not expected for that client (only Spark has a ticket tracker; only the Django family tracks retiring APIs) | `views.pipeline()` on the local block |
| Pipelines | each GitHub Actions workflow on main (tests including the Airflow DAG tests, ML pipeline, Terraform, both deploys, data update, push check): its last run and last 10, each linked to its log | GitHub's API, once per 5 minutes |
| Model | scoring's response time this session; PSI per top feature against the retrain line | the live scoring service, `/api/system` |
| Details | every repository, the deploys, the nightly reports | the live website |

Colours: green working, amber attention (works, but something to look at), red down or missing where expected, grey not expected.

## What it reads, and what it doesn't yet

It reads only what needs no Google Cloud login:

- **The live website**, GET `/api/home`, `/api/scopes`, `/api/system` only. `/api/system` already brings the model in production, the deploys and the D2 reports, through the website's own service account.
- **The live scoring service**: `POST /score` on `deploy.toml [smoke] sha`, sent with the website's `Origin`, so the check fails the way a visitor's browser would if CORS stopped letting the website in.
- **GitHub Actions** on this public repository, unauthenticated: 60 calls an hour per address, one call per 5 minutes here. Run names, states, times and links only; actors and commit authors are dropped.
- **A block on this machine**, read-only, for the pipeline grid.

Nothing it shows names a person: the website's answers carry none (S9's test), `views.pipeline()` counts rows and quotes parse errors with their file, and GitHub's people fields are dropped (`tests/test_ops.py`).

### Next: the Google Cloud sources

These need a Google Cloud login. The plan is the engineer's own (`gcloud auth application-default login`), with `roles/viewer` on the team project, which Rochan grants. Nothing in the console uses one yet.

| Source | Adds | Read with |
|---|---|---|
| Cloud Monitoring alert incidents | the alerts open now (the ones paging Slack), on the Overview | `monitoring.alertPolicies`, `projects.alerts` / incidents (Monitoring API v3) |
| Cloud Monitoring uptime checks | each check's result by region | `uptimeCheckConfigs`, `timeSeries` `uptime_check/check_passed` |
| Cloud Run job executions | each nightly `meridian-refresh` run: passed or failed, how long, a link to its logs | Cloud Run Admin API v2 `jobs/*/executions` |
| Cloud Scheduler | whether the nightly refresh is scheduled and enabled | Cloud Scheduler API `jobs.get` |
| Airflow | each DAG run, task by task, per repository | Airflow's REST API through an IAP tunnel to the VM (`gcloud compute start-iap-tunnel`), as engineers reach the VM now |

Two smaller steps that need no new reads:

- **Slack for the pipeline grid**: a Cloud Monitoring uptime check that fails when a block's pipeline has a red step, with an alert policy on the existing Slack channel. It needs the grid served somewhere Cloud Monitoring can reach, so it waits on the website serving it or on a private service.
- **A link tile** on the product dashboard (`product.tf`) pointing engineers here.

## Tests

`tests/test_ops.py` (Model-Deployment, CI's deploy shard): the URLs from `deploy.toml`, the website paths it may read (no others, no full URLs), the scoring check's Origin and CORS reading, GitHub read once per TTL with no people kept, the server on 127.0.0.1 only. `views.pipeline()` is tested in `Data-Pipeline/tests/test_views.py` on the fixture, with planted problems (missing commits, a file that won't parse, mostly unresolved uses).
