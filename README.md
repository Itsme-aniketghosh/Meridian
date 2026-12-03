# Meridian

Meridian joins code, git and Jira to show every call site of a dying internal API, who owns it, how risky it is, the hidden cross-team chains between tickets, and why the work stalled.

[![Meridian's launch video: highlights, looping without sound](docs/media/meridian-intro.gif)](docs/media/meridian-intro.mp4)

The launch video's highlights loop above without sound. Watch the whole video, 35 s with sound: [docs/media/meridian-intro.mp4](docs/media/meridian-intro.mp4).

What we hold to:

- Code is the truth. Jira is the plan.
- The map is append-only and dated.
- The same snapshot and config give the same output.
- We only suggest. No PRs, no filed tickets. Self-maintaining APIs come later.
- What isn't in the map isn't in the output, and we always report what we missed.

The data pipeline is in [Data-Pipeline/](Data-Pipeline/README.md), with its course report in [Data-Pipeline/report/REPORT.md](Data-Pipeline/report/REPORT.md).

Phase 2, the defect-risk model and the multi-agent product, is in [Model-Pipeline/](Model-Pipeline/PLAN.md):
- Report: [Model-Pipeline/report/REPORT.md](Model-Pipeline/report/REPORT.md). The model ships: 2024 PR-AUC 0.268 vs lines × files 0.214, paired +0.054 [+0.028, +0.081].
- Architecture page: [Model-Pipeline/report/architecture.html](Model-Pipeline/report/architecture.html) (open in a browser): the agents, tools, LLM tests and self-improving loops.
- Open gaps and what happens to them: [Model-Pipeline/GAPS.md](Model-Pipeline/GAPS.md).

Phase 3, the deployment and the website, is in [Model-Deployment/](Model-Deployment/PLAN.md):
- Report: [Model-Deployment/report/REPORT.md](Model-Deployment/report/REPORT.md).
- Stand it up on your own Google Cloud project with one script: [Model-Deployment/DEPLOY.md](Model-Deployment/DEPLOY.md).
- The ML Expo demo (Dec 8): [Model-Deployment/EXPO.md](Model-Deployment/EXPO.md).
- The website is [Data-Pipeline/site/](Data-Pipeline/site/) (React and Vite), served by `meridian-views` on Cloud Run. To run it locally on the example data, start the API from `Data-Pipeline/` with `python -m meridian.views --fixture --serve 8765`, then run `npx vite` in `Data-Pipeline/site/` and open http://localhost:5173.

How to run the tests: [TESTING.md](TESTING.md).

## Logos

All in [docs/brand/](docs/brand/). Never both together: the welcome page uses the wordmark, and inside the app (the sidebar, the favicon, the app icon) the M stands alone.

| File | Use it for |
|---|---|
| [meridian-wordmark-white.png](docs/brand/meridian-wordmark-white.png) | The wordmark, white on transparent: slides and posters on a dark ground |
| [meridian-wordmark-on-black.png](docs/brand/meridian-wordmark-on-black.png) | The wordmark on black, ready to post |
| [meridian-m.svg](docs/brand/meridian-m.svg) | The M alone |
| [meridian-m-tile.svg](docs/brand/meridian-m-tile.svg) | The M on its dark tile: favicon and app icon |

<img src="docs/brand/meridian-wordmark-on-black.png" alt="The Meridian wordmark" width="420" />

| Doc | What's in it |
|---|---|
| [01 Problem](docs/01-problem.md) | Why migrations don't finish |
| [02 Product](docs/02-product.md) | Views, build order, gaps |
| [03 Data](docs/03-data.md) | Datasets, measured facts, schema |
| [04 Architecture](docs/04-architecture.md) | Exact rules per stage, the agents and the self-improving loops |
| [05 Test](docs/05-test.md) | Tests, pass bars, week-1 checks |
| [06 Dead ideas](docs/06-dead-ideas.md) | Rejected, and why |
