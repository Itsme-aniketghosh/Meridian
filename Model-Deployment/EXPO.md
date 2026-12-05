# ML Expo, Tue Dec 8: the demo, and what's left before it

The expo (8:30–1:30, Google Cambridge) asks for working systems, not slides (PLAN §16). Visitors use the Meridian website, which is served by `meridian-views` on Cloud Run and reads one block. A visitor has a few minutes. They should leave knowing two things: what Meridian does for a team retiring an API, and that it runs and watches itself.

Status, Dec 4: the code froze on Dec 3 (tag `freeze-dec3`), and the live website is tag `expo-freeze-2026-12-04` (revision `meridian-views-00037-jar`). Every code step for the expo is merged. What's left is in the by-day list below: warm instances, the fresh-project run's write-up, the walk-through video, rehearsals and the report's last figures.

## What's on the table

| Screen | What it is | Where it comes from |
|---|---|---|
| **The website** | The welcome (pick a role and a team), then My work, Overview, Retirements, the migration, My team, Check a push, ticket tools | `Data-Pipeline/site` (Vite + React), served by `meridian-views` on Cloud Run (`views.yml`), data from `/api/*` on the real block `c5118b019d642a9b` |
| **The launch video** | 60 s, on loop between visitors: one API being retired at Northwind, a made-up company; the real website following each role through it; the logo | [`docs/media/meridian-launch-northwind.mp4`](../docs/media/meridian-launch-northwind.mp4) |
| **The system, live** | Cloud Monitoring's product dashboard (the website, scoring, data, Airflow, all alerts), SLO budgets and cost per 1,000 scores, the last deploy's run summary (canary, rollback), Slack | S6 `product.tf` and `dashboard.tf` (#171, #211, #219), `deploy.yml`, S7 |
| **The laptop** | The repo, a terminal for `curl /health` and the export file | — |

The website's top line on every page says which block it reads, the snapshot date and coverage. Rows that come from the fixture `acme/shop` carry a **Sample data** banner. Say so when a visitor is looking at one.

## The demo: three minutes

Start on the welcome screen. Pick **Migration lead** (every team) for doors 1 and 2; switch with **Change** in the sidebar.

1. **Overview** (40 s), repository `django/django`.
   - Read the headline: the share of the code that hasn't changed in a year, measured back from Django's latest commit in the block.
   - Click the busiest area in the treemap. **Start here** lists the files a newcomer should read first.
   - Switch the repository to `apache/spark` to show **Where bugs came from**. Only Spark has bug history, because SZZ ran through its Jira keys. Hover a hotspot for its fix keys.
   - **Who calls out** on a Django-family repo shows the methods still calling the retiring APIs.
   - Click **Export for Claude Code**: one file a coding agent reads first. It holds facts only (no people, no ticket text), and nothing is sent anywhere.
2. **A stalled team** (60 s). Go to Retirements, then `url` in `django-oscar/django-oscar`, then The migration.
   - The team is **Stalled**: no change to its 247 call sites since Dec 2019.
   - Its reasons are ranked in the auditor's order (never notified, orphaned owner, test gap with 28 pieces of evidence): reasons, never probabilities.
   - **Copy note** gives the template a lead would paste.
   - Open the team's list: 28 files, riskiest first.
3. **Check a push** (40 s). Change the role to **Senior engineer**, go to Check a push, choose **A past Spark commit**, pick one of the three examples and press **Check it**.
   - The live model answers with a review priority and a plain reason: a ranking among past Spark changes, never a raw probability.
   - P9 flags on lines × files, not on the model. The model can't reach the 0.80 precision bar, so it never decides an alert.
   - Nothing blocks a merge.
4. **The system, live** (40 s), on the second screen:
   - the product dashboard's budgets and cost;
   - the deploy run where the canary took 10% for 3 minutes and moved to 100%;
   - the planted slow image the canary rolled back;
   - Slack's messages.

   Then the drift story: real drift (`prior_bug_fixes`, PSI 0.33) triggers a retrain, and the gate keeps the old model when the new one isn't better.

When a visitor asks what went wrong along the way, tell them about the `#6921` gate bug, the Windows 413 flake and the CI break when two PRs met.

### The stalled-team story: settled

The real block has **no `blocked_by` rows**, so it can't show a team waiting on another team's code. Use the two halves:

- **Real (door 2 above):** `django-oscar/django-oscar` on `url`. It's stalled, with ranked reasons and evidence, from block `c5118b01`.
- **Upstream wait, from the fixture, labelled:** Fulfillment waits on Platform's `shared/client.py`. Show it only if asked "can it tell who's blocking whom?", and point at the Sample data banner.

### Questions visitors ask

| Question | Answer |
|---|---|
| Does it name people? | No. Teams only, on every page and in the export. A test renders every page on the real block and fails on any name (S9, `test_views_no_names.py`). |
| Why doesn't the model raise the alert? | It ranks pushes well (val PR-AUC 0.41 against a 0.12 base rate) but can't reach 0.80 precision at any useful recall, so P9 alerts on lines × files and the model is shown as a ranking. |
| What does it cost? | About cents a day. It scales to zero (`[warm] instances = 0` in `deploy.toml`), and the uptime check's calls often keep one up. For the expo, one instance of each service stays warm from the evening of Dec 7 to 2 pm on Dec 8 (`instances = 1`). The dashboard's panel shows cost per 1,000 scores; the phase budget is about $10. |
| What happens when a deploy is bad? | The smoke test compares `/score` with the model pipeline's own risk. A canary gets 10% for 3 minutes on errors and p95. Any failure rolls back, and Slack says so. |
| Does an LLM see my input? | No. Every input is a fixed choice. The texts come from the block, gated against its facts. |

## The videos

- **The launch video: done.** 60 s, made with HyperFrames from the website's own screens, filled with a made-up customer (Northwind), never real data: [`docs/media/meridian-launch-northwind.mp4`](../docs/media/meridian-launch-northwind.mp4). It loops at the table and opens the repo's README. Music: "Happy Beats / Business Moves vol. 1" by Sascha Ende, [ende.app](https://ende.app) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
- **The walk-through (S8): Dec 6**, 5–10 minutes, from Cloud Shell:
  1. `bootstrap.sh` on a fresh project, sped up, ending in `curl /health`.
  2. The website's three doors, as in the demo.
  3. A push to `Model-Pipeline` that changes the model: `model.yml` promotes it, `deploy.yml` builds it, smoke test, canary, 100%, Slack "deployed".
  4. The planted slow image: the canary fails, rolls back, and Slack says so.
  5. The refresh job: drift found, retrain, the gate's verdict.
  6. The dashboard: budgets, cost, scores by model version.

## Done for the expo

Everything the earlier version of this file asked of each owner is merged:

- **The website on Cloud Run:** the image, start and `--host 0.0.0.0` (#196), Terraform (#201), live on block `c5118b01` (#203), deployed by `views.yml` with a smoke test and rollback (#198), its own uptime check and alert (#206). The cold start is fixed by reading the block's texts at start (#212). The welcome screen and the logo rules are in (#214, #215, #216).
- **Check a push from the browser:** CORS is set by `deploy.yml` from the views URLs (#201), and Check a push has three Spark examples.
- **The no-names test** renders every page and `/api/*` answer on the real block (#196).
- **The live session** (Nov 28, #193): `wrong-risk` stopped at the smoke test with 0% traffic, `slow` failed the canary and rolled back in 5 s, a normal run went through the canary to 100%. Three of the four Slack messages are report figures (#199).
- **The system panel** (`/api/system`, #200) and the product dashboard in Terraform (#211; one dashboard since #219).
- **Checked Dec 3:** `views.yml` on main is green after #216, and the product dashboard and the website's uptime check are applied. The report's Dec 3 dashboard shows the website and scoring up from every region (REPORT §5.4).

## What's left, by day

| When | What | Who |
|---|---|---|
| Dec 3–5 | Read the website's cold start in Cloud Run's logs | Utkarsh |
| Dec 3–5 | The fresh-project run happened on Dec 3 (a teammate who didn't build it; the Airflow VM fix in DEPLOY.md's Troubleshooting). Still to do: write down every step that wasn't the login or the project id | whoever ran it |
| Dec 3–5 | The report's last TODOs: one by-hand refresh run with retrain on, for the "retrain triggered" Slack message (Utkarsh); a screenshot of the dashboard's top row and of one fired alert (Rochan, Vishwa); the phase's real spend from the billing page (Rochan); the fresh-project result (whoever runs it) | as named |
| Dec 6 | The walk-through video (above), together: each person records the part they built | everyone |
| Dec 7 | Submit. The rehearsal on the live URL, everyone on their part of the demo | everyone |
| Dec 7, evening | Warm instances: `[warm] instances = 1` in `deploy.toml`, then apply. Check both `meridian-risk` and `meridian-views` answer at once, then open every page once: `python Model-Deployment/views_warm.py --url https://meridian-views-541739670966.us-east1.run.app` (under a minute; then no visitor waits for a page to be built) | Rochan |
| Dec 8, 2 pm | `[warm] instances = 0` again, then apply | Rochan |

Not before the expo: C4's live matches (count them once the views have served visitors), C2's gate line lists, and skipping a just-rolled-back champion.

On the day, bring the laptop with the repo, a second screen for the dashboard and Slack, and the launch video ready to loop.
