<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/meridian-wordmark-white.png" />
  <img src="docs/brand/meridian-wordmark-dark.png" alt="Meridian" width="520" />
</picture>

**Unified intelligence for your codebase.**

Meridian joins code, git and Jira to show every call site of a dying internal API, who owns it, how risky it is, the hidden cross-team chains between tickets, and why the work stalled.

[Live website](https://meridian-views-541739670966.us-east1.run.app) · [Launch video](docs/media/meridian-launch-northwind.mp4) · [How it's built](#how-its-built) · [Website code](Data-Pipeline/site/) · [Deploy](Model-Deployment/DEPLOY.md) · [Deployment video](https://drive.google.com/file/d/1AXIzvESzLH6YW0i2SsXpzvMhq31x1O-w/view) · [ML Expo demo](Model-Deployment/EXPO.md) · [Tests](TESTING.md)

<br />

<a href="docs/media/meridian-launch-northwind.mp4"><img src="docs/media/meridian-launch-northwind-preview.gif" alt="Meridian's launch video: highlights, looping without sound" width="820" /></a>

<sub>The highlights loop without sound. Click for the whole video, 60 s with sound.<br />Music: "Happy Beats / Business Moves vol. 1" by Sascha Ende, <a href="https://ende.app">ende.app</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).</sub>

</div>

<br />

## What we hold to

- Code is the truth. Jira is the plan.
- The map is append-only and dated.
- The same snapshot and config give the same output.
- We only suggest. No PRs, no filed tickets. Self-maintaining APIs come later.
- What isn't in the map isn't in the output, and we always report what we missed.

## The three phases

| Phase | What it is | Start here | Report |
|---|---|---|---|
| 1. Data pipeline | Code, git and Jira joined into one dated map | [Data-Pipeline/](Data-Pipeline/README.md) | [REPORT.md](Data-Pipeline/report/REPORT.md) |
| 2. Model pipeline | The defect-risk model and the multi-agent product | [Model-Pipeline/](Model-Pipeline/PLAN.md) | [REPORT.md](Model-Pipeline/report/REPORT.md) |
| 3. Deployment | Cloud Run services and the website | [Model-Deployment/](Model-Deployment/PLAN.md) | [REPORT.md](Model-Deployment/report/REPORT.md) |

**Phase 2.** The model ships: 2024 PR-AUC 0.268 vs lines × files 0.214, paired +0.054 [+0.028, +0.081].
- [Architecture page](Model-Pipeline/report/architecture.html) (open in a browser): the agents, tools, LLM tests and self-improving loops.
- [Open gaps](Model-Pipeline/GAPS.md) and what happens to them.

**Phase 3.**
- [DEPLOY.md](Model-Deployment/DEPLOY.md): stand it up on your own Google Cloud project with one script.
- [The deployment video](https://drive.google.com/file/d/1AXIzvESzLH6YW0i2SsXpzvMhq31x1O-w/view): that script end to end on a new Google Cloud project, recorded Dec 6, then the monitoring and retraining on the team's project.
- [EXPO.md](Model-Deployment/EXPO.md): the ML Expo demo (Dec 8).
- The website is [Data-Pipeline/site/](Data-Pipeline/site/) (React and Vite), served by `meridian-views` on Cloud Run.

## How a team uses it

**The job:** your platform team is retiring an internal API, say `url()` from `django.conf.urls`. A dozen teams still call it, nobody knows who's stuck or why, and the removal date is in March. Without Meridian that's a spreadsheet, a Slack thread and a lot of chasing. With it, everyone works from one website:

1. **A lead asks for it, a teammate approves it.** On Retirements, **Retire an API** (Tech lead and Migration lead only) opens a GitHub issue. Meridian replies on it with a pull request that adds the API to its config (`meridian.toml`, the dataset's `symbols`; `.github/workflows/retire.yml`), with its replacement and removal date, if given, in `retirements.toml`. For an API already tracked, the same form sets or changes only that plan. Once a teammate merges it, the next full pipeline run finds every call site, by team, and the site shows it when that run's data is deployed. Nobody edits the config by hand.
2. **The migration lead sees who's stuck.** Retirements lists it, stalled first, and says in one sentence where it stands: "247 calls in 28 files. Nobody has changed them since Dec 2019. No ticket covers them yet." Under it, **What to do next** (draft the ticket, start with the busiest file, open the migration) and **Why it's stuck** in plain words, each with what to do about it. In the migration, setting the removal date answers *will we make it?*: "Won't make it at this pace: it needs 21 a week."
3. **They chase the right team with the right message.** **Copy note for the team** gives a message about the stuck team's real problem. In **Raise a ticket** they copy the missing ticket as Jira or Slack text and paste it in. Meridian never files or sends anything itself.
4. **The team's tech lead plans the work.** My work → *Needs you* opens the team's checklist (My team): every file, a one-line swap for each, and a ticket draft. Untick what isn't this sprint, and the draft and swaps follow.
5. **An engineer does it.** My work → **An afternoon**: the files that fit. Before merging, Check a push says how carefully it needs reviewing. Nothing blocks a merge.
6. **A new engineer gets started.** Overview: where the work is, what breaks, which files to read first, and an export for Claude Code. My work as an Intern: a few safe first changes.
7. **Next morning the numbers move.** The nightly run sees the removed call sites, the team goes from Stalled to Moving, and the ETA updates.

## The website, page by page

The website is read-only: it reads the code, the git history and the tickets, and never writes to them. Its two actions, for the lead roles only, are links to places that sign you in: Retire an API opens a GitHub issue, and **Run now** (the sidebar's data pipeline line: last run, next nightly run) opens the pipeline job in Google Cloud, where only the people allowed to run it can. On the welcome screen you pick a role (Tech lead, Senior engineer, Intern or Migration lead) and a team. The sidebar then shows only that role's pages.

| Page | For | What you get | What you can do there |
|---|---|---|---|
| **My work** | Tech lead, Senior engineer, Intern | Your team's part of every migration. A lead sees where it's stuck and who to chase; a senior sees what to change and what's in the way; an intern gets a safe first change and what to read first | Pick **how much time you have** (an hour, an afternoon, this week) and the file list trims to fit. Open any file's checklist or a stuck migration |
| **Overview** | Everyone but interns | A repository in five minutes: where the work is, what breaks, what to read first | **Find an area or file**, click the map, read **Start here**, hover the bug hotspots, **Export for Claude Code** (one file of facts, no names) |
| **Retirements** | Migration lead, Tech lead | Which retirements need you: every API being retired, grouped Needs you, Moving and Done, each with its next step and, when planned, its removal date (days left, late in red) and replacement. Pick one: where it stands in one sentence, what to do next, and why it's stuck | **Search** APIs and repositories, filter by status, **Retire an API** (or set the removal date and replacement of one already tracked), raise the missing ticket, open the migration |
| **The migration** | Opened from Retirements | Which team holds the date, most calls left first. Pick a team: what to do next, why it's stuck in plain words, in the order Meridian checks the reasons | The **removal date** starts on the planned one; change it to see *On time*, *Late by N weeks* or *Won't make it at this pace*, and what each team needs a week. **Copy a note** for the team that's stuck |
| **My team** | Opened from a migration | Your team's checklist for one API: the files, a one-line swap for each, a ticket ready to paste | **Untick files** you're not doing now: the ticket draft and the swaps follow. Copy the swaps and the draft |
| **Raise a ticket** | Tech lead, Migration lead | The tickets your tracker is missing, one per team, written from the code; and existing tickets to fix | **Copy ticket** as **Jira, Slack or plain text**, or **Edit** it first. Meridian never files or sends anything |
| **Check a push** | Senior engineer, Intern | How carefully to review a change before merging: High, Medium or Low, from the live model, which learned from Spark's history only (for other code the page says the score is a rough guide) | **Paste your change** (a diff or `git diff --numstat`), check a **past Spark commit**, or **make one up** (pick Spark files, a size for each and a message). It never blocks a merge |

## How it's built

Every page above reads one file: the **block**, a SQLite file with one `run_id` that the data pipeline publishes each night. Everything else exists to build that block, explain it, score changes against it, or watch it. Three pictures, from the whole system down to the AI agents. Blue is the model's path; ↻ marks a loop that makes Meridian better as it runs.

### Figure 1b · The whole system

One lane per layer, and every box names what it runs on. The numbered arrows follow the data, from a lead's request at the top left to the people at the bottom.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/architecture/system-dark.png" />
    <img src="docs/media/architecture/system-light.png" alt="The whole system in five lanes. GitHub: the repository, retire.yml, CI, the model, deploy and views workflows, Terraform. Data and AI: the data pipeline, the block, the AI agents, the model pipeline, Artifact Registry. Live on Cloud Run: meridian-views, Vertex AI with Gemini, meridian-risk. Every night and watching: Cloud Scheduler, the meridian-refresh job, the cache and monitor buckets, Logging and Monitoring. People: everyone in a browser, and the team on Slack." width="100%" />
  </picture>
</p>

<details>
<summary><b>What each numbered arrow means</b></summary>

1. A lead's **Retire an API** opens a GitHub issue; `retire.yml` answers with a config PR, and a teammate merges it.
2. The merged config says what to track; the data pipeline reads the code, git history and tickets.
3. Each run publishes one block: a SQLite file with one `run_id`.
4. The AI agents read each stalled team's facts from the block.
5. The orchestrator and writer call Gemini on Vertex AI; answers are cached and committed, so the site makes 0 LLM calls.
6. `meridian-views` loads the block at start and serves every page from it.
7. The model pipeline trains on the block's Spark commits.
8. A model that beats the champion and passes the gate is registered.
9. `deploy.yml` ships the champion to `meridian-risk`: 10% canary, then 100%, or rollback.
10. Check a push: the website calls `POST /score`.
11. Cloud Scheduler starts the refresh job at 03:00 UTC.
12. The job pulls new Spark commits and Jira tickets and writes a new block.
13. It saves `history.pkl` and the drift report.
14. If drift says retrain, it refits; a model that isn't better is refused.
15. Every call and event writes one JSON log line.
16. Alerts reach the team in Slack.
17. Everyone uses the same read-only site, by role.
18. `model.yml` trains and gates on every change to the model code.

</details>

### Figure 1a · The data pipeline

The first box of the data lane, opened up. Two Airflow DAGs run the same Python steps: `meridian_update` every night, and `meridian_rebuild` on Sundays from scratch, which must match it byte for byte. A run that fails validation never reaches the site, which keeps the last good block. Each step, its command and its tests: [Data-Pipeline/](Data-Pipeline/README.md).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/architecture/data-pipeline-dark.png" />
    <img src="docs/media/architecture/data-pipeline-light.png" alt="The data pipeline. Inputs: 22 GitHub repositories, Apache Spark Jira tickets and GitLab tickets. Inside Airflow on a Compute Engine VM: collect, then history and scan, then owners and resolve, then join, graph, validate and publish, ending in one SQLite block in a private Cloud Storage bucket. The Sunday rebuild adds bias with Fairlearn, the Great Expectations audit, and a byte-for-byte compare." width="100%" />
  </picture>
</p>

### Figure 2 · The AI agents, and what happens when one fails

LLMs write the explanations on the site; code decides everything else. One stalled team goes top to bottom: the auditor's rules rank why it's stuck, Gemini plans and writes, and the fact gate rejects any sentence with a number, file or team that isn't in the data. Each red line is a failure and the blue box that takes over, so every stalled team gets an answer and no page waits on an LLM. The exact rules: [docs/04-architecture.md](docs/04-architecture.md) §6–7.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/architecture/agents-dark.png" />
    <img src="docs/media/architecture/agents-light.png" alt="The multi-agent architecture. Auditor (rules) gives ranked reasons; the orchestrator gives a plan; the context builder gives the key files and facts; the writer gives draft text; the fact gate passes text whose every fact is in the data; it goes on the site. On failure: a bad plan goes to the rules plan; a failed context tool goes to the graph walkers; a rejected text goes to the next model up; rejected at the top, a template with the same facts ships. With the LLM off, every step uses rules or templates." width="100%" />
  </picture>
</p>

### Why it's built this way

| We chose | Instead of | Because |
|---|---|---|
| Airflow on a VM that's on 01:45–06:00 UTC only | Cloud Composer | About $12 a month instead of $300–400. We run and patch the VM ourselves |
| Cloud Run for the website and the model | GKE or a Vertex AI endpoint | Scales to zero, so idle costs $0. The price is a cold start |
| One SQLite block per run | A database server | The same inputs give the same bytes, every number traces back to a row, and the site can't write |
| tree-sitter plus Jedi | Text search or tree-sitter alone | Jedi tells one `url` from another: 265 of 265 Django lines found, 0 false hits |
| A random forest | Logistic regression, LightGBM | It beat today's rule on 2024 (PR-AUC 0.268 vs 0.214). It learned from Spark only, so elsewhere its score is a rough guide |
| Rules first, an LLM only where it writes | An LLM deciding facts | Code checks every fact, a template ships if a text fails, and cached answers mean the site makes 0 LLM calls |
| Gemini 3.8 Flash writes, 3.1 Pro only plans | One model for everything | Flash was picked from 4 models on 204 real tasks: cheaper per text, with the bigger model as a fallback |
| A read-only website whose actions are links | Buttons that write | Retire an API opens a GitHub issue and Run now opens the job in Google Cloud, so GitHub and Google check who may act |
| Everything in Terraform, with Workload Identity | Console clicks, service-account keys | One script stands it up on a new project; the university blocks keys anyway |

**See it deployed.** [DEPLOY.md](Model-Deployment/DEPLOY.md) stands all of this up on your own Google Cloud project with one script. The [deployment video](https://drive.google.com/file/d/1AXIzvESzLH6YW0i2SsXpzvMhq31x1O-w/view) runs that script on a new project, checks the endpoint and the website, then walks through the monitoring, the drift alert and retraining on the team's project. How we tested each box above: [TESTING.md](TESTING.md) and the [phase 3 report](Model-Deployment/report/REPORT.md).


## Run the website locally

On the example data, in two terminals:

```
cd Data-Pipeline && python -m meridian.views --fixture --serve 8765
cd Data-Pipeline/site && npx vite
```

Then open http://localhost:5173. How to run the tests: [TESTING.md](TESTING.md).

## Docs

| Doc | What's in it |
|---|---|
| [01 Problem](docs/01-problem.md) | Why migrations don't finish |
| [02 Product](docs/02-product.md) | Views, build order, gaps |
| [03 Data](docs/03-data.md) | Datasets, measured facts, schema |
| [04 Architecture](docs/04-architecture.md) | Exact rules per stage, the agents and the self-improving loops |
| [05 Test](docs/05-test.md) | Tests, pass bars, week-1 checks |
| [06 Dead ideas](docs/06-dead-ideas.md) | Rejected, and why |

## Logos

All in [docs/brand/](docs/brand/). Never both together: the welcome page uses the wordmark, and inside the app (the sidebar, the favicon, the app icon) the M stands alone.

<p align="center">
  <img src="docs/brand/meridian-wordmark-on-black.png" alt="The Meridian wordmark on black" width="360" />
  &nbsp;&nbsp;
  <img src="docs/brand/meridian-m-tile.svg" alt="The M on its tile" width="120" />
</p>

| File | Use it for |
|---|---|
| [meridian-wordmark-white.png](docs/brand/meridian-wordmark-white.png) | The wordmark, white on transparent: slides and posters on a dark ground |
| [meridian-wordmark-dark.png](docs/brand/meridian-wordmark-dark.png) | The wordmark, near-black on transparent: light grounds |
| [meridian-wordmark-on-black.png](docs/brand/meridian-wordmark-on-black.png) | The wordmark on black, ready to post |
| [meridian-m.svg](docs/brand/meridian-m.svg) | The M alone |
| [meridian-m-tile.svg](docs/brand/meridian-m-tile.svg) | The M on its dark tile: favicon and app icon |
