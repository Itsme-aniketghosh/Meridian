# S4 refresh job: run log, Fri Nov 20 2026 (packet days 1 and 2)

The job image, and the Spark-only update run locally end to end. Branch `utkarsh-refresh`, cut from `rochan-s1-terraform` at `b275174` (D4's `deploy.toml` and `deploy_config.py` are only there). Python 3.11.17 (`.venv`), Docker 29.9.2, macOS.

**Data root:** `~/Desktop/Meridian-refresh-data`, outside the repo. It holds copies (APFS clones) of the Spark mirror and the `jira`, `szz`, `scan`, `resolve` and `diffs` caches from the main data root. It's a separate root because `publish` prunes old runs' folders and mirror refs under its own root, so the main root's `published/` and `refs/runs/` were never touched. **Store:** `local:~/Desktop/Meridian-refresh-data/store`, a folder that stands in for the GCS buckets. Nothing went to GCP.

**S5's monitor:** `Model-Deployment/monitor/{__init__.py,drift.py,monitor.toml}` were copied from `origin/vishwa-monitor` (`ac64cb8`) into the working tree, untracked, for these runs. They're Vishwa's and aren't committed here. They come in with her PR.

## Summary

| # | What | Verdict |
|---|---|---|
| 0 | Dry run, laptop and image | PASS |
| 1 | Image build | PASS: 1 min 26 s cold, 2.05 GB |
| 2 | Imports in the image (every part, `model.data`, `model.refresh`, `monitor.drift`, git 2.47.3) | PASS |
| 3 | Run 1, full job | **FAIL**, at validate: 8 data errors from the migration-side floors. Alert path exercised (logged; no webhook set) |
| 4 | Fix: Spark-only settings | Validate on run 1's block: 0 errors, 3 warnings, PASS |
| 5 | Run 2, full job | **PASS**: 142 s, block `d18aa548f8ca5f98`, D2 report, retrain = true |
| 6 | Run 3, fresh data root, block pulled from the store | **PASS**: nothing new, 0.5 s |
| 7 | Tests, `Model-Deployment/tests` | PASS: 40 tests (16 new in `test_refresh.py`, Rochan's 24) |
| — | Warnings to look at | WARN: 2 new validate warnings with Spark alone (below) |

## 0. Dry run

```
.venv/bin/python Model-Deployment/refresh/job.py --data-root /tmp/x --store local:/tmp/y --dry-run
docker run --rm meridian-refresh --dry-run --store local:/work/store
```

Every step is printed in order: pull, anything_new, collect, history, scan, resolve, owners, join, graph, validate, publish, table, drift, push, retrain, done. The first dry run on the laptop stopped at drift ("monitor/drift.py isn't here") before S5's files were copied in, which was the expected check. After the copy: PASS on both.

## 1–2. Image

```
docker build -f Model-Deployment/refresh/Dockerfile --build-arg GIT_SHA=$(git rev-parse HEAD) -t meridian-refresh .
```

The build exited 0 in 1:25.7 the first time. The rebuild after the settings fix used the cache. The image is 2.05 GB, mostly LightGBM, SHAP, MLflow and Optuna from the model's pins, kept for the retrain step. The import check inside the image printed `IMPORTS-OK`. **PASS.**

## 3. Run 1: FAIL at validate

Started 2026-11-20 (UTC), HEAD `b275174`.

```
.venv/bin/python Model-Deployment/refresh/job.py --data-root ~/Desktop/Meridian-refresh-data --store local:~/Desktop/Meridian-refresh-data/store
```

| Step | ms | Note |
|---|---:|---|
| pull | 0 | empty store: `last_run` null |
| anything_new | 3,596 | "nothing published yet": new |
| collect | — | Jira delta pulled: 2,416 tickets changed since the last pull. Run `a2d09b7c292dea78` |
| history | 527,227 | 46,226 first-parent commits, 61,723 tickets. SZZ cache cold for the new commits |
| scan, resolve | 109, 88 | Spark has no tracked old names: nothing to scan |
| owners, join, graph | 2,275 · 3,345 · 596 | |
| validate | exit 4 | **8 errors** |

The errors: `rows` for candidate, resolution, call_site, call_edge, module_import and blast_radius ("0 rows, expected at least 1"), and `coverage` for call_sites_resolved and call_sites_owned ("0 of 0, floor 0.95"). They're the migration side's floors in `settings.toml [validate.rows]` and `[validate.coverage]`, measured on the Django runs. A Spark-only run fills none of those tables by construction. The Spark, ticket and SZZ tables passed.

The job did what it should: D5 line with `severity: ERROR` and `outcome: failed`, `meridian.alert` called ("refresh job failed at update: exit 4 …"; only logged, since `MERIDIAN_SLACK_WEBHOOK` isn't set locally), no publish, nothing pushed, exit 1.

## 4. Fix: the Spark-only settings

`job.spark_settings()` writes `settings.spark.toml` without those 6 row floors and 2 coverage floors, and the job points `MERIDIAN_SETTINGS` at it. Nothing else changes: `tickets_mapped_jira` (0.50) and every other floor, limit and section stay as they are. A test checks this, and the job stops if `settings.toml`'s layout changes.

```
MERIDIAN_DATA=... MERIDIAN_SETTINGS=.../settings.spark.toml .venv/bin/python -m meridian.validate --run-id a2d09b7c292dea78 --config .../meridian.spark.toml
```

1,045,878 rows in 30 tables · 0 errors · 3 warnings. **PASS.**

## 5. Run 2: PASS

2026-11-20T22:11:56Z to 22:14:18Z. Same command as run 1.

| Step | ms |
|---|---:|
| pull | 0 |
| anything_new | 971 |
| collect | (in update) |
| history | 51,502 |
| scan · resolve | 61 · 89 |
| owners · join · graph | 2,551 · 3,668 · 648 |
| validate | 12,479 (0 errors, 3 warnings) |
| update, parts' sum | 70,998 |
| table (`model.data`) | 3,590 |
| drift | in done |
| push | 87 |
| **done, whole job** | **142,160** |

- **Block** `d18aa548f8ca5f98`: Spark at master `094e460b44f705f0ff92b87583310638604a2acb`, snapshot_at `2026-11-20T22:11:57Z`, 46,227 first-parent commits, 61,723 tickets, 1,045,931 rows. 361.6 MB in the store under `block/`, with `latest.json` written after the file.
- **D2 report** `monitor/reports/d18aa548f8ca5f98.json`: 650 commits from 2026-10-21 to 2026-11-20 against 26,050 train rows. PSI 0.351 on `la` (median 29 → 87), 75% of features drifted. **retrain: true**. `decay` is null until S5's decay check is in.
- **Retrain step:** logged as "due, not wired yet". It's the packet's Tue Nov 24 item.
- **Refresh speed (PLAN §6, ≤ 10 min, new block to monitoring report):** 142 s with warm caches on a laptop. Run 1's history took 527 s with the SZZ cache cold for the new commits. **PASS on a laptop**. Not measured in Cloud Run yet.

## 6. Run 3: nothing new, PASS

A fresh data root with only the Spark mirror, and the same store.

pull 100 ms (`last_run` d18aa548f8ca5f98, `latest.json` and the 361 MB block copied into `published/`) → anything_new 444 ms ("data 0 days old · 0 new commits", exit 99) → done, "nothing new", exit 0. Nothing collected, nothing pushed.

## 7. Tests

```
.venv/bin/python -m unittest discover -s Model-Deployment/tests
```

Ran 40 tests, OK. `test_refresh.py` covers:
- the Spark-only config and settings
- `model.toml` with only the run_id moved
- the store
- D2's keys
- the steps in the DAG's order
- the pointer pushed after its file, then the report
- nothing new ending the run
- a failed part alerting and exiting 1 with nothing pushed
- the last block pulled first
- D5's keys, with no `@` on any line

The run tests skip when S5's `drift.py` isn't in the tree.

## Warnings

1. `ticket.created_at`: 289 invalid dates (SPARK-5xx, year 0010–0012). The team run `c5118b019d642a9b` has the same warning. Not new.
2. `person_alias.email`: 1 of 3,875 missing. **New with Spark alone**: the team run's other datasets hide it. To check with Chaitali (identity).
3. `file_owner.n_commits`: 20.6% outside the IQR fences 0..0. **New with Spark alone**: Spark's author-mode owners leave the quartiles at 0, so the fence is degenerate. Warning only.

## Open for the next days

- **Cloud Run sizing:** the job's disk is in memory. The Spark mirror is 659 MB, the checkout and caches more, and the block 361 MB, against `[jobs.refresh] memory = "4Gi"`. Measure it on Mon Nov 23, then raise the memory or mount the cache bucket (with Rochan).
- **A cold cloud run** has no mirror and no Jira or SZZ cache: a full Jira pull (61,723 tickets) and a cold SZZ won't fit the 1 h timeout. S10's cache in `buckets.cache` is needed before the first cloud run, not after it. Move it to Mon Nov 23.
- **Every block retrains** under the 50% rule (Vishwa's finding). This run shows it too: 75% drifted. The thresholds are signed off today.
- **D2's owner is S5.** `job.d2()` wraps `monitor.drift`'s report until S5 writes D2 itself.
- **No `--prev-run`** yet: the first Spark-only block has no earlier Spark-only run to compare with. From the second cloud run on, the job can pass the last block's run as prev, once its `out/` is kept in the cache bucket.

---

# Sat Nov 21 2026: history.pkl for the serve image (Rachna's #148 handoff)

#148 (S2) scores a push from `Model-Deployment/serve/history.pkl` (`python -m serve.precompute --block …`), which has to be in the serve image's build context. CI has no block, so the refresh job makes it. Branch `utkarsh-history-pkl`, from main `99231cf`.

| # | What | Verdict |
|---|---|---|
| 1 | #148's `model/data.py` refactor (`History` class) gives the same feature table | **PASS**: byte-identical on both blocks |
| 2 | The job: `history_pkl` step after publish; push puts `history/<run_id>.pkl` and `history.pkl` after the block, before `latest.json` | Done |
| 3 | Tests: 20 in `test_refresh.py` (4 new), 65 in `Model-Deployment/tests`; flake8 as CI runs it | **PASS** |
| 4 | Run 4: the whole job with #148's serve code, on the local data root | **PASS**: 277 s, block `68c476cf891853a2`, history.pkl 7.6 MB in 7.7 s |
| 5 | That history.pkl scores pushes like a block replay | **PASS**: 30 of 30 pushes, 0 feature rows differ, max risk gap 1.1e-16 |
| 6 | Job image on main: copies `serve/*.py`, imports | **PASS**. `precompute.py` isn't on main yet, so the job skips the step and logs it |

## 1. The feature table under #148

`python -m model.data --config <model.toml> --published <published>`, from #148's tree (`cea3772`, a scratch worktree) and from main, same machine:

| Block | #148 | main | Committed |
|---|---|---|---|
| `c5118b019d642a9b` (the training block) | `9c0ab22048fff931ac89e27c20112c56` | `9c0ab220…` | `9c0ab220…` |
| `d18aa548f8ca5f98` (Nov 20) | `187cfd8a1a9692d2b4ece33a8ee00346` | `187cfd8a…` | n/a |

`features.schema.json` is identical too. The refactor changes no feature.

## 2. The step

- `history_pkl` runs `python -m serve.precompute --block <data root>/published/<run_id>.sqlite --run-id <run_id> --out <work>/history.pkl` from `Model-Deployment/`. It uses the endpoint's own code, so the job and `/score` can't drift.
- The D5 line carries `history_md5` and `history_mb`. While `serve/precompute.py` isn't in the tree, the step logs "skipped" and the job goes on.
- Push order: block file → `history/<run_id>.pkl` → `history.pkl` → `latest.json` → D2 report. `history.pkl` is the name `deploy.yml` reads.
- Image: `COPY Model-Deployment/serve/*.py`, plus its allowlist line. Never `history.pkl` itself.

## 4. Run 4

2026-11-22, from #148's tree with this branch's `job.py`. Data root `~/Desktop/Meridian-refresh-data`, local store.

| Step | ms |
|---|---:|
| pull (last run d18aa548f8ca5f98) | 1 |
| anything_new | 1,853 (published over 20 h ago: new) |
| history · scan · resolve | 98,789 · 132 · 183 |
| owners · join · graph · validate | 4,349 · 6,823 · 1,161 · 23,061 |
| **history_pkl** | **7,742**: 7.6 MB, md5 `dac5da24f2c18f6fc1b7992fcfd4e5cc` |
| table | 6,441 |
| drift | 625 new commits, retrain = true (PSI 0.358 on `la`, 75% drifted) |
| push | 145 |
| **done** | **277,346**, exit 0 |

277 s against run 2's 142 s: history took 99 s against 52 s, on a busier laptop. It's under the 10-minute bar either way.

## 5. Does it score like the block?

`serve.scorer.Scorer(history=<store>/block/history.pkl)` against `Scorer(block=<68c476cf block>)`, on the 30 newest first-parent Spark commits sent as pushes (numstat, subject, author hash):
- 30 of 30 have identical feature rows, and the largest risk difference is 1.1e-16.
- Start: 3.0 s from history.pkl against 4.65 s from the block. The slowest push took 102 ms, cold.
- `/health` is ok, with champion `85b4684a…` and md5 `2a0c9cc6…`.

## For Chaitali (deploy.yml)

Before `docker build`, copy `gs://<buckets.block>/history.pkl` to `Model-Deployment/serve/history.pkl`. The deploy account needs read on the block bucket. Until the job runs in the cloud, one history.pkl from the current block can be put there by hand (through Rochan).

## 6. history.pkl moves to deploy.toml [serve_history] (Nov 22)

Chaitali's PR 1 adds `[serve_history]` (D4): `bucket = "cache"`, `object = "history/latest.pkl"`, read by deploy.yml. The job now reads the same table, so the two can't disagree.

| Check | Result |
|---|---|
| `job.main` passes `cfg["serve_history"]` to `Job` | PASS (`test_main_reads_serve_history_from_deploy_toml`) |
| Push order: block → `cache/history/<run_id>.pkl` → `cache/history/latest.pkl` → `latest.json` → report | PASS |
| No root `history.pkl` in the block bucket any more | PASS |
| With `bucket = "block"` it writes `block/history/latest.pkl` (Rochan's other option, one value) | PASS |
| `python -m unittest discover -s Model-Deployment/tests -p "test_*.py"` | PASS, 93 tests |
| `flake8 --config ../Data-Pipeline/setup.cfg refresh tests/test_refresh.py` | PASS |
| Job's write access to the cache bucket | already granted: `iam.tf` `refresh` is objectAdmin on all three buckets |

No live run: the change is only where the file goes. The "For Chaitali" note above is replaced by `[serve_history]`. The deploy account's read on that location is Rochan's grant.

## 7. Run 5: the first history/latest.pkl, for the hand upload (Nov 24)

The tracker: the first `history/latest.pkl` goes up by hand before deploy.yml is unpaused. My account has no role on the team project (run.jobs.get, artifactregistry and storage.objects.list all denied), so the job can't be deployed or run in Cloud Run from here. Main's job (after #156) ran locally instead, and the file goes to Rochan to upload.

```bash
.venv/bin/python Model-Deployment/refresh/job.py --data-root ~/Desktop/Meridian-refresh-data --store local:~/Desktop/Meridian-refresh-data/store
```

| Step | ms |
|---|---:|
| pull (last run 68c476cf891853a2) · anything_new | 0 · 2,860 (new) |
| history · validate · update total | 115,806 · 22,542 · 151,511 |
| history_pkl | 8,149: 7.6 MB, md5 `3b766ff017b23595323dd4142bb4ed56` |
| table · drift | 6,328 · 634 new commits, retrain = true (PSI 0.3585 on `la`, 75% drifted) |
| push | 155: `cache/history/a0274ceee5c11a53.pkl`, `cache/history/latest.pkl`, no root history.pkl |
| **done** | **242,012**, exit 0. Block `a0274ceee5c11a53`, Spark at `26c4d283` |

Check (scratchpad `check_history.py`, run 4's check as a script), 30 newest first-parent Spark commits as pushes: 30 of 30 identical feature rows, max risk difference 1.1e-16. Start 2.96 s from history.pkl against 5.16 s from the block; slowest push 93 ms. `/health` ok, champion `85b4684a…`, md5 `2a0c9cc6…`. No email-like string in the file's bytes. PASS.

Handed to Rochan for `gs://<buckets.cache>/history/` (both names). Open: the job itself in Cloud Run needs a person with access, or roles for me.

## 8. The five review fixes (Nov 24)

| Fix | Change | Check |
|---|---|---|
| GCS token per call | `GcsStore.token()` keeps nothing; every call asks the metadata server (which renews it itself), else `gcloud` | PASS: 2 calls, 2 tokens, each sent |
| Stream the upload | `put` hands the open file to urllib with `Content-Length`: sent in blocks, the 361 MB block never in memory | PASS: the body is the file object, size 5000 |
| Model version at run time | `event()` reads `champion.json` for every D5 line, so a promotion mid-run shows | PASS: "old" then "new" |
| Non-root, pinned base | `python:3.11.15-slim-trixie@sha256:90744cff…`; user `meridian` uid 10001 owns `/work` only | PASS: test on the Dockerfile; built image: `uid=10001`, `/work` writable, `/app` not, `--dry-run` ok |
| Guard the Slack tail | `scrub()`: emails, bearer and key=value tokens, `ya29.` and GitHub tokens, the Slack webhook, `user:pw@` URLs, signed-URL signatures. Applied to the alert's subject, its last 10 lines (300 chars each) and the D5 `error`. A guard that fails withholds the text | PASS: 4 tests, ordinary errors kept as they are |

`python -m unittest discover -s Model-Deployment/tests`: 110 tests, OK. flake8 clean. Image build 168 s, 2.07 GB (trimming it is a separate step).

Not checked here: a real upload to GCS (no access on the team project yet), and a full run inside the container.

## 9. Trimmed image, and run 6 in the image (Nov 24)

**Trim.** `refresh/requirements.txt` holds only what the job imports, at the pipeline's pins (a test checks each pin against Data-Pipeline's and Model-Pipeline's). Out: dvc, dvc-gs, gcsfs, anthropic, google-genai, google-auth, requests, shap (with numba and llvmlite). Every module the update, the table, drift, precompute and the retrain (`model.run_all --refit`: train, evaluate, bias, gate, registry) import loads in the image. **2.07 GB → 1.54 GB.**

**Run 6**, the real job in the trimmed image as uid 10001, on the laptop's data root (a macOS folder mount):

```bash
docker run --rm -v "$HOME/Desktop/Meridian-refresh-data:/work" meridian-refresh:trim --data-root /work --store local:/work/store
```

| Attempt | Result |
|---|---|
| 1 | **FAIL at collect in 3.6 s**: `curl` isn't in the image (collect fetches Jira with it). Every earlier container run was `--dry-run`, which never calls it, so the first cloud run would have failed here. Fixed: `curl` in the apt line, and a test on the Dockerfile's tools |
| 2 | collect PASS (Spark at `d1c23f14`, Jira base + 6 deltas, run `d185bd9d4e1e4bea`), as the non-root user. history ran 21 min and was stopped by hand: SZZ's `git blame` through the macOS mount (settings.toml warns: over an hour on a Mac folder mount). Cloud Run uses its own disk |

**Memory, sampled every 5 s (73 samples): peak 5.151 GiB**, over the job's 4 GiB ([jobs.refresh] memory). `szz_workers = 4` ran 4 SZZ processes on a 2-CPU job. Fixed: the job's settings set `szz_workers` to its CPUs (2), tested against `deploy.toml`. Expected about 2.5–3 GiB; **not yet measured**: the first cloud run (native disk, 2 CPUs) measures it.

Tests: 115, OK. flake8 clean. Nothing published by run 6 (stopped before publish): `latest.json` is still `a0274ceee5c11a53`.

## 10. S10: the caches kept in GCS between runs (Nov 24)

Cloud Run starts every run on an empty disk, so without this each run re-clones Spark, re-pulls Jira and re-blames every fix commit (SZZ). Now:
- **restore_cache**, after pull and before the status check: `buckets.cache/job-cache/snapshots-cache.tar.gz` into `snapshots/_cache`. Unpacked beside the folder and swapped in, with tarfile's `data` filter (no path escapes). None or broken: a cold run, logged, never a failure.
- **save_cache**, after the push: `snapshots/_cache` as one gzip'd tar (level 1, git packs don't shrink), streamed up. A failed save is a WARNING, and the run still exits 0.
- Not saved when there's nothing new. The object sits outside `history/`, so the deploy account can't read it.

**Run 7**, the job on an **empty** data root, the store holding the laptop's cache (`local:` store, same code as GCS):

| Step | ms |
|---|---:|
| pull · restore_cache | 264 · **8,526** (860.5 MB) |
| anything_new | 674 (new) |
| history (SZZ: **9,967 of 9,968 fix commits reused from the cache**) | 110,671 |
| scan → validate | 36,298 |
| history_pkl · table | 7,232 · 6,624 |
| drift | 636 new commits, retrain = true (PSI 0.3714 on `la`) |
| push · **save_cache** | 110 · **25,413** (860.9 MB) |
| **done** | **268,949**, exit 0. Block `5a67be59246fb0e6` |

**269 s on an empty disk**, against PLAN §15's 10-minute target. The cache step pair adds 34 s. A cloud cache holds Spark only (~720 MB); this one carries the laptop's Django caches too.

**Memory finding:** Cloud Run's disk is memory. A run's files: snapshots 1.1 GB (mirror and checkout), `out/` 0.65 GB, two blocks 0.69 GB, the archive 0.86 GB at save, ~3.3 GB in all, plus SZZ's processes (5.15 GiB peak with 4, run 6). `deploy.toml [jobs.refresh] memory` goes 4Gi → **8Gi**, the most 2 CPUs allow (about 1 cent a run). Terraform applies it.

Tests: 123, OK (8 new for the caches). flake8 clean. Not checked: the GCS round trip itself (no access yet), and memory on Cloud Run.

## 11. Run 8: the first run on Cloud Run, cancelled; the timeout goes to 2 h (Nov 25)

Image `refresh:7900227ad8f2` (main, `linux/amd64`, digest `a33b09fe…`, uid 10001) pushed to `meridian-images`; `meridian-refresh` updated with `--image` only (8Gi, 2 CPUs). Execution `meridian-refresh-95gln`, started 00:59 UTC.

| Step | Time (UTC) | Note |
|---|---|---|
| pull | 00:59:32 | the block bucket is empty: no `latest.json` |
| restore_cache | 00:59:32 | cold: none in the store yet |
| anything_new | 00:59:33 | nothing published yet: a full first build |
| collect | 00:59:33 → 01:34:36 | **35 min**: clone (~1.7 min), then every Jira ticket, 61,915 at ~2,000 a minute. Run `c5247e95d77998d3`, Spark at `581c83b7` |
| history | 01:34:36 → | commits and tickets keyed by 01:36:24, then SZZ cold (every fix blamed) |
| cancelled | 01:53:09 | SZZ had run 17 min with ~6 min to the 1-hour limit and ~5 min of steps after it, so it couldn't finish. Cancelled by hand so the job's retry wouldn't start another cold hour |

No failure, no retry, no out-of-memory error in 54 min. Nothing was written to the buckets: the cache is saved only at the end.

**Why:** with an empty cache, collect alone takes 35 min on Cloud Run, then SZZ has every fix commit to blame. A cold run doesn't fit in 1 h. It happens once: the first run that finishes saves `job-cache/`, and the next ones take ~5 min (run 7).

**Fix:** `deploy.toml [jobs.refresh] timeout_s` 3600 → **7200**, and the live job set the same (`gcloud run jobs update --task-timeout 2h`) so Terraform agrees once this merges. Next: rerun once, cold, with 2 h.

Not measured: memory (my account reads logs, not Cloud Monitoring metrics).

## 12. Run 9: the first complete run on Cloud Run (Nov 25)

Execution `meridian-refresh-hcx2c`, image `refresh:7900227ad8f2`, 2 CPUs, 8Gi, 2-hour limit (#166). Cold: no cache, empty block bucket. **Succeeded in 1 h 6 min 21 s**, no retry, no failure.

| Step | Time |
|---|---:|
| pull · restore_cache · anything_new | 0.1 s · 0.05 s (cold: none in the store yet) · 0.5 s (nothing published yet) |
| collect (clone + all 61,916 Jira tickets) | ~36 min (02:26 → 03:02) |
| history (SZZ cold: **9,972 fix commits, 0 reused**, 26,994 bug_inducing rows) | 27.6 min |
| scan · resolve · owners · join · graph · validate | 0.4 · 1.0 · 8.0 · 13.2 · 2.8 · 37.9 s |
| history_pkl | 17.0 s: 7.6 MB, md5 `e02c1aa7f353dc240c99ff8205afb823` |
| table | 12.9 s: 42,138 rows, md5 `399fa60b…` |
| drift | 645 new commits, **retrain = true** (PSI 0.3679 on `la`, 75% drifted) |
| push | 6.8 s: block `952ff020887c15b3`, `history/952ff020887c15b3.pkl` and `history/latest.pkl`, `latest.json`, the D2 report |
| save_cache | 41.6 s: **831.4 MB** to `job-cache/snapshots-cache.tar.gz` (Spark only) |
| **done** | **3,963.9 s**, exit 0 |

Checked in the cache bucket: `history/latest.pkl` md5 `e02c1aa7…` matches the log line, and `job-cache/snapshots-cache.tar.gz` is 831,413,669 bytes. The block bucket now holds the first block and `latest.json` (written by the job; my account can't read that bucket).

A cold run is a one-time cost: 36 min collect and 28 min SZZ. The next run restores the cache and should take ~5 min (run 7: 269 s).

## 13. Run 10: the first warm run on Cloud Run (Nov 25)

Execution `meridian-refresh-rrt4w`, 18 min after run 9. **Succeeded in 45 s** (22.2 s in the job itself).

| Step | ms |
|---|---:|
| pull (last run `952ff020887c15b3`, the block from GCS) | 4,753 |
| restore_cache | **16,673: restored, 831.4 MB** |
| anything_new | 780: "0 new commits", nothing new |
| done | 22,228, outcome "nothing new", exit 0 |

Proven in the cloud: run 9's cache comes back on Cloud Run's empty disk in 17 s, and a day with nothing new ends in under a minute, with nothing pushed. Not yet proven in the cloud: a warm run with new commits (Spark had none in the 18 minutes). Locally that took 269 s (run 7); the next run after Spark's next commits measures it.

**End to end:** Chaitali's live deploy runs (no-traffic 03:34 UTC, normal 03:38 UTC) copied `history/latest.pkl` 3 minutes after run 9 wrote it, so live `/score` (`meridian-risk-00003-biw`) serves run 9's history (block `952ff020`, md5 `e02c1aa7…`): refresh job → `latest.pkl` → deploy → `/score`.

## 14. The retrain step, switch off (Nov 25)

- **deploy.toml [retrain]:** `enabled = false`, `until = "gate"`, `dispatch = false`. Off: when D2 says retrain the job logs "due, switch off ([retrain] enabled = false)" and calls `notify("drift", …)`, the hook for S7's Slack messages (Chaitali); nothing else runs.
- **On:** `model.refresh --refit --until gate` on the new block, in a writable copy of Model-Pipeline under `/work/refresh/retrain` (`/app` is read-only for uid 10001); Data-Pipeline is linked. A refit that fails or loses warns; the run still exits 0. Past the registry, a promotion sends D3 (`repository_dispatch` "champion-updated", `{version, md5, reason, report}`) when `dispatch` is on, with `MERIDIAN_GITHUB_DISPATCH`.
- `model.refresh` gets `--until` (passed to `run_all.run`; absent, nothing changes). The image adds the champion's `model.joblib` (the gate re-scores it) and `reports/tuning_*.json` (the refit's best params).

**Checked, inside the image** (`meridian-refresh:retrain`, arm64, block `5a67be59246fb0e6`), with the switch on: data → train (refit 3 kinds) → seed noise → evaluate → bias → gate, **stopped after gate in 80 s**. Gate passed: candidate forest, PR-AUC **0.40667** against the champion's 0.40667 re-scored on this table (floor 0.4001), lines × files 0.3191, bias 0 open flags of 5. On the laptop the refit can't load LightGBM (macOS has no `libomp`); the image has `libgomp1`.

**Two findings for the team:**
1. The registry can't promote from the image: `--push` refuses there (dirty = unknown), and a retrain's version (the git sha) is the champion's. So `until = "gate"` until the team picks a fix.
2. The refit scores the same as the champion. New commits only add rows to `none` (their labels aren't mature), and train 2015–2022 / val 2023 don't move until the snapshot crosses into a new year, so a refit on today's block can't beat the champion by 2 SDs. Drift fires every day, but a retrain has nothing new to learn from yet.

Tests: Model-Deployment 146 OK (10 new: the switch, the copy, a failed refit, promotion and dispatch, D3's body); Model-Pipeline `test_refresh` + `test_run_all` OK (1 new). flake8 clean.

## 15. Integration tests, Nov 26–27 (runbook: Aniket)

Main untouched: the switch stayed off in git. Branch `integration-nov26` (never merged) built three one-off images from main `b24a698` (#178 in), pushed as `refresh:integration-t1/t2/t3`, and `meridian-refresh` pointed at each in turn (2 CPUs, 8Gi, 2 h). No Slack webhook is attached to the job yet, so every message below was **logged, not posted** (the user's call: run now, verify from the log).

| Test | Image (branch commit) | Execution | Time (UTC) | Result |
|---|---|---|---|---|
| **T1** drift → refit → gate | t1: `[retrain] enabled = true` (`28b8b76`) | `meridian-refresh-pqhss` | 01:46–01:54, **7 m 57 s** | **PASS.** Block `f7e29d294a25d27f`; drift `retrain = true` ("PSI 0.4401 ≥ 0.25 on la", 649 new commits); retrain "refit passed gate; stopped there, nothing registered" (101 s); one "retrain triggered" message; no drift message from the job (`slack_drift = false`, S6's alert is the one). Green |
| **T4** nothing new | t1 again | `meridian-refresh-qx7g8` | 01:56, **47 s** | **PASS.** "nothing new", exit 0, no alert |
| **T2** not better, kept | t2: + `model.toml [gate] min_lift = 0.5`, `stale_after_hours = 0` (`38d8c82`) | `meridian-refresh-jnj8t` | 01:57–02:06, **8 m 39 s** | **PASS.** Block `32c12880a83af45b`; gate "FAIL (1 of 5 checks)", `model.refresh` exit **3**; retrain WARNING "not better, kept: the gate refused the refit, the champion stays"; one "retrain triggered: not better, kept". Green. **Finding:** `model.gate` also raises its own `ERROR: ALERT model gate failed: forest not registered` ("sent to no channel" today). With Slack connected, a refused refit would post an ERROR next to the warning |
| **T3** a real failure | t3: `[retrain] until = "nope"`, `stale_after_hours = 0` (`9023b3e`) | `meridian-refresh-np82w` | 02:07–02:22, 2 attempts | **PASS.** `--until 'nope': not a step`, exit 1; D5 `ERROR retrain failed`; alert "refresh job failed at retrain: exit 1: …", never "not better". Red. **Note:** `max_retries = 1` reran the whole job (attempt 1), so a deterministic failure alerts twice and costs ~7 min more; each attempt had already published its block (`2cb1af90…`, `fe8ab09a…`) before retrain |
| **T5** model.yml → deploy.yml | main | GitHub Actions (Chaitali) | Nov 27 | **PASS.** `model.yml` by hand on main: green in 2 m 26 s, champion unchanged (`85b4684ae336`), nothing registered. `deploy.yml` started on its own 3 s later (`workflow_run`), green in 56 s: "85b4684ae336 already serves, nothing to deploy". No build, push, traffic move or Slack. `/health` still `85b4684`, `00003-biw` at 100%. `deploy.yml` off again |

**After:** `meridian-refresh` back on main's image `refresh:b24a69839863` (switch off, `until = "gate"`, `stale_after_hours = 20`, `min_lift = 0.0`, all checked inside the image). Confirmation run `meridian-refresh-xfgs2`: 50 s, cache restored, "nothing new", champion `85b4684a`. Green.

**S10, measured in the cloud at last:** T1 is the first warm run with new commits on Cloud Run: **7 m 57 s** end to end (cache restore 17 s, update 178 s, refit 101 s, cache save 44 s), against PLAN §15's 10-minute target. T2: 8 m 39 s.

**Cost:** ~1,960 s of job time at 2 vCPU and 8 GiB, at `deploy.toml [cost]` list prices: about **$0.13** for all runs, before the free tier (Dec 5: those are the services' prices; at the jobs' price it is about $0.10, §19). **Memory:** not measured (my account reads logs, not Cloud Monitoring); no out-of-memory error in any run.

**Reviewed (Rachna, Nov 27):** T1–T5 green and testing the right things. Decided: promotion goes through `model.yml` on main, and the job stops at the gate, which also settles D3 (no dispatch from the job). Still unproven: a promotion that moves traffic, and real Slack delivery from the job (tomorrow's canary and webhook). Findings 1 and 2 are fixed in the next PR (§16).

**Open question (Aniket's):** how a refit reaches the registry. Answer: (c) for the expo (show T1/T2 and T5 as the two halves). (b) would put the new block's feature table, real names, in a public repo. (a) is the join after the expo, once the registry versions retrains as `<sha>-<block run_id>`.

## 16. Alert fixes live, webhook on, the first nightly (Nov 27–28)

**#180 (Rachna's findings 1 and 2 from §15):**
- The retrain subprocess runs without the alert secrets, so `model.gate`'s own ERROR alert can't post from the job. The job's message is the only one.
- On Cloud Run, a failed attempt that will be retried logs "failed, will retry" (WARNING) and doesn't alert; only the last attempt alerts. Outside Cloud Run every failure alerts.
- 201 tests. Merged Nov 27.

**Webhook and schedule (Rochan, Nov 27–28):** the daily schedule unpaused (03:00 UTC), applied with the Airflow VM (#191) on Nov 27; `MERIDIAN_SLACK_WEBHOOK` attached to `meridian-refresh` on Nov 28 at 07:07 UTC, after the first nightly (audit log).

**The first nightly, on image `b24a698`** (before #180): execution `meridian-refresh-cfk8j`, 03:00:03–03:06:05 UTC Nov 28, **6 min 2 s**. **PASS.**

| Step | ms | Note |
|---|---:|---|
| restore_cache | 17,401 | |
| update | 179,470 | history 123 s, validate 33 s: block `2191749f1ff8d2ad` |
| history_pkl, table | 15,549 · 11,924 | |
| drift | 0 | `retrain = true`: PSI 0.4616 ≥ 0.25 on `la` |
| push, fallback | 5,946 · 2,704 | |
| save_cache | 35,211 | |
| retrain | 0 | "due, switch off ([retrain] enabled = false)" |
| done | 344,131 | ok |

No Slack from the job: the switch is off and `slack_drift = false` (S6's log-based alert is the drift message).

**#180 deployed (Nov 28):** image `refresh:d808fe5098dd` (main `d808fe5`, `linux/amd64`, digest `9d5ea52a…`, uid 10001) built from a clean checkout of main. Inside the image: `--dry-run` printed every step through `done`, outcome ok. Pushed to `meridian-images`; `meridian-refresh` updated with `--image` only. After: 2 CPUs, 8Gi, 7200 s, 1 retry, env `MERIDIAN_DEPLOY_PROJECT` and `MERIDIAN_SLACK_WEBHOOK`, unchanged. No by-hand run: tonight's nightly is the first on this image.

## 17. The website goes live: Terraform, CORS, the expo block, `meridian-views` (Dec 1, 23:20–23:55 UTC)

After #201 (`views.tf`, Score it's risk URL, CORS) and #202 (Rochan: the Airflow start fix and `[warm]`). Utkarsh, with project roles from Rochan (editor, run.admin, storage.admin, projectIamAdmin, iam.serviceAccountAdmin).

| # | Step | Command / what | Result | Verdict |
|---|---|---|---|---|
| 1 | Access | `gcloud run services list`, `gcloud storage ls gs://…-tfstate/`, project IAM | both services listed; state bucket readable | PASS |
| 2 | What's live | `gcloud run services describe meridian-views` | the service already existed (Nov 29, placeholder `hello` image, account `meridian-views`): applied from Rochan's local Terraform, never pushed. Its state had the views service, account, deploy and public grants and the block grant | WARN: main behind live |
| 3 | `terraform.tfvars` | not in git; rebuilt from the state (billing account, Slack channel, 1 refresh developer, no alert emails, no Airflow users) | gitignored | PASS |
| 4 | Full plan from main `d7377d1` | `terraform plan` | 4 add, 2 change, 1 destroy: would have put back the Airflow start script without the Nov 29 fix, and widened the block grant from one object to `blocks/` | **not applied** |
| 5 | Targeted plan | `-target` the 3 new grants: deploy reads `meridian-views` (CORS), views reads `meridian-risk` and the monitor bucket (system panel) | 3 add, 1 change (the account's display name), 0 destroy. Approved by Utkarsh | PASS |
| 6 | Apply | `terraform apply targeted.tfplan` | 3 added, 1 changed, 0 destroyed | PASS |
| 7 | `views.yml` by hand, run 46770764841 | main `d7377d1` | revision `meridian-views-00003-buv` failed to start: `start.py` 404 on `blocks/c5118b019d642a9b/meridian.sqlite`. **The expo block had never been uploaded.** No traffic moved; Slack "(website) deploy stopped" | FAIL |
| 8 | `deploy.yml` enabled by hand (approved), run 46770950077 | plant none, move traffic | smoke, 10% canary, 100%: `meridian-risk-00012-pub`, `MERIDIAN_CORS_ORIGINS` = both `meridian-views` URLs. Then disabled again | PASS |
| 9 | CORS check | `curl -X OPTIONS` with `Origin` | the website's origin: 204 with `Access-Control-Allow-Origin`; `https://evil.example`: 403 | PASS |
| 10 | The expo block | `published/c5118b019d642a9b.sqlite` (= `out/…` = `rebuild/out/…`, md5 `036cbe47c07e3c4ba6eaf349fb8cc2a1`, 407,801,856 B) to `gs://…-meridian-block/blocks/c5118b019d642a9b/meridian.sqlite` | crc32c `9/LKyw==` both sides. Kept whole: `views.py` reads `person` to drop names from the export, so a copy without it would be less safe | PASS |
| 11 | `views.yml` again, run 46771743726 | | revision `meridian-views-00004-fim`: the block in 4.9 s, then "writing the texts" ran past Cloud Run's 4 min startup probe (`DEADLINE_EXCEEDED`). Its log: the block has none of the writer's 6 indexes | FAIL |
| 12 | Indexes | `python -m meridian.writer --run-id c5118b019d642a9b --index --db <copy>` (no rows change) | built `ix_git_commit_author`, `ix_git_commit_sha`, `ix_commit_file_sha`, `ix_commit_file_path`, `ix_person_alias_person`, `ix_team_map_subject` in 2 s. Local start to listening: **43 s → 17 s**. `integrity_check` ok | PASS |
| 13 | Upload the indexed block | same object, overwritten | 667,623,424 B, crc32c `j1Av1Q==` both sides | PASS |
| 14 | `views.yml` again | main `f5145a8` | `meridian-views-00005-jax` ready in **102 s** (block 5 s, texts ~95 s), smoke tests, 100% | PASS |

**Live checks after step 14:**

| Check | Result | Verdict |
|---|---|---|
| `/api/home` | block `c5118b019d642a9b`, real, 7 sections | PASS |
| Score it in a browser, the 3 examples | 0.49 (96th percentile), 0.12 (50th), 0.04 (10th): CORS and `VITE_RISK_URL` together | PASS |
| `/api/system` | no errors: model `85b4684` md5 `2a0c9cc6…`, 7 deploys, 5 D2 reports | PASS |
| No names, live | 50 API pages and 80 exports (40 repos, Claude and Codex) against the block's 8,266 people (`agents.names`) and an email pattern: the only match is each Claude export's own `# CLAUDE.md` heading | PASS |
| Methods on views | POST, PUT, DELETE, PATCH: 501 | PASS |
| Paths | `../` normalised by Google's front end (302); encoded `%2e%2e%2f`: 403; `/tmp/block/meridian.sqlite` gives the site's `index.html`, not the file | PASS |
| TLS | http → https (302) | PASS |
| `/score` limits | a 300 KB body: 413; GET 404, PUT and DELETE 501 | PASS |
| Security headers on the site | none (no CSP, `X-Frame-Options`, `X-Content-Type-Options`); `.app` is HSTS-preloaded | WARN: read-only, no sign-in, after the freeze |
| Firewall, IPs, buckets, IAM, secrets | 1 ingress rule (IAP SSH, 35.235.240.0/20); no public IPs; all 4 buckets public-access-prevention enforced, no public members; no public project grants; secrets read only by their jobs | PASS |

**Left as it is:** `meridian-risk-00006-cab` keeps its public tag `p-85b4684ae336` (the planted slow image) until after the expo, for the system panel's deploy history (Utkarsh, Dec 1). The failed `meridian-views-00004-fim` keeps its tag `s-d7377d1b6657` at 0%: it never became ready, so its URL serves nothing.

**Main vs live:** a full plan from main `f5145a8` plus this PR's `views.tf` (the block grant is that one object, as applied Nov 29) and a `views_urls` output: **No changes. Your infrastructure matches the configuration.**

## 18. The website as a product, and an end-to-end check of what each role sees (Dec 1–2)

**Deploys, `views.yml` by hand on main** (Utkarsh): #204 (Home as an overview, no internals on screen, review priority, light/dark switch) → `meridian-views-00007-xez`, 100% after 113 s. #205 (My work by team and level, the demo's welcome screen) → `meridian-views-00009-qux`, 100% after 124 s. Both checked on the project-number URL: the welcome screen, a role and team picked, My work, no internal terms on any page. PASS.

**End-to-end check, every team in every role** (local site on the same indexed block; the test reads expectations from the API, never from the site's code):

| Step | What | Result | Verdict |
|---|---|---|---|
| 1 | Expected per team from the live API: `/api/scopes`, `/api/owner` per API, `/api/consumer` per team and API | 43 teams, 68 team-API pairs, 367 file rows; each pair's call sites left equals the sum of its files | PASS |
| 2 | The same from the block (`call_site`, newest version per id at the snapshot, `status = 'present'`, KNOWLEDGE-BASE `site_now`) | 68 pairs, 1,526 call sites: every pair and every file count equal to the API's | PASS |
| 3 | The live site (00009-qux), 43 teams × tech lead, senior engineer, intern, plus migration lead: menu, sidebar, numbers, rows | tech lead 43/43; migration lead correct | PASS |
| 3 | (same) | senior and intern: **a file calling two retiring APIs was listed once per API** (`tests/i18n/tests.py` 4 times in the `tests` team's top 6), and the files number counted it that often (tests 36, really 32; contrib.admin 18, really 13). 12 of 43 teams, all inside Django | FAIL |
| 4 | Fix (`work.js`): one row per file, calls summed across APIs ("9 to ugettext, 8 to ungettext_lazy…"), the file's bug history, opens on the API it calls most | 343 distinct files | — |
| 5 | Rerun, local, all 43 × 3 + migration lead | 128 of 129 pass; intern · django-tenants had no Start here: its files are all in `examples/`, an area with no change in 90 days | FAIL |
| 6 | Fix: a quiet area falls back to the repository's most-changed files, and says so | django-tenants: "Your area is quiet: the files this repository changes most"; django-oscar unchanged | PASS |
| 7 | Cold start: views API stopped, welcome screen opened | was "Couldn't load the teams" until a refresh. Now "Starting up, one moment…", retried every 5 s; the API back, 43 teams appeared with no refresh | PASS |

**Open, not code:** a cold start on Cloud Run takes ~100–120 s (block copy ~9 s, then the texts); the first visitor after ~15 idle minutes waits. `[warm] instances = 1` from the evening of Dec 7.

## 19. #240 applied: the budget runs to Dec 31, and the image repo keeps 10 (Dec 5)

**Apply** (Rochan, `terraform apply` from main `cdd83e5`): the plan showed 0 to add, 2 to change in place, 0 to destroy, as #240 said: `meridian-images` keeps the newest 10 versions of each image (was 3), and the budget's end date moves from Dec 7 to Dec 31.

**Main vs live:** a full plan from main `cdd83e5` after the apply: **No changes. Your infrastructure matches the configuration.**

**A refresh run's cost, corrected.** Cloud Run bills a job at the jobs' list price: in us-east1, $0.000018 per vCPU-second and $0.000002 per GiB-second (Google's Cloud Billing Catalog, read Dec 5). §15 used `deploy.toml [cost]`, which holds the services' request-based prices ($0.000024 and $0.0000025) for the dashboard's cost per 1,000 scores. At 2 vCPU and 8 GiB the job costs $0.000052 a second, at list price, before any free tier:

| What | Time | At the jobs' price |
|---|---|---|
| The nightly runs, Nov 28 – Dec 5 | 355–640 s (6–11 min) | 1.8–3.3 cents each, about 2 cents |
| §15's integration tests | about 1,960 s | about $0.10 (§15 said $0.13) |
| A cold first run (§12) | about 66 min | about 20 cents |
