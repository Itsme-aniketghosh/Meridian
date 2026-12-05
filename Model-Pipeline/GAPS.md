# Gaps: what's open, how we close it, who owns it

Written Nov 11. Scope is the architecture only: nothing here deploys anything. Nothing here retrains the model or touches 2024 either. The one exception is the P9 rule (gap 4), which has to be written down before the 2024 run.

**Deadline: everything is done by the end of Thu Nov 12.** Whatever isn't goes into the report as an open gap. Everyone works in parallel. The one wait is the LLM client (gap 1), about an hour. Until it lands, build against the fake `llm` the tests already use.

## LLM first, then switch to ML once it clears a high bar

Where a trained model isn't good enough yet, an LLM does the job now, and every answer it gives is checked and saved. The saved answers that pass the checks become training examples for the cheaper model. Once the cheaper model clears the bar, we switch to it, and the LLM stays as the fallback for the cases it can't handle.

| Component | Now | Switch to | The bar for switching | Fallback after the switch |
|---|---|---|---|---|---|
| Diff drafter (packages) | LLM on the lines the codemod doesn't match | The codemod, learned from the LLM diffs that passed | ≥ 90% match with the real after-line, on repos the codemod didn't learn from | LLM for lines the codemod refuses |
| Jev (router) | The hosted model that wins the comparison | Phi-4-mini locally, or a small classifier trained on the saved picks | Within 3 of the 30 held-out tasks of the hosted model, with p95 inside CI's budget | Hosted model, then the rules |
| Writer | LLM, with a template when the gate rejects | No ML switch: writing text stays an LLM job. We switch down to the cheapest model that passes | Within 2 points of the best gate pass rate | Template |
| P9 defect risk | **Lines × files, not an LLM** | The champion model | Precision ≥ 0.80 on 30 alerts, and beats lines × files with its interval above 0 | Lines × files |

Every switch follows four rules:
1. The bar is written before anything is measured.
2. It's measured on data the cheaper model never saw.
3. It's checked again on every run, and if the model drops below the bar we switch back.
4. The report shows both numbers.

Why P9 never uses an LLM:
- It runs on every push, and an LLM would cost money on each one.
- Its answer would change from run to run.
- It would be deciding a fact (is this commit risky?), and in this architecture LLMs write text and code, never facts ([06-dead-ideas](../docs/06-dead-ideas.md)).

The same goes for the defect labels: the LLM may audit them (gap 6), but it never writes them.

## After phase 2 (Nov 15)

The report is merged and nothing here changes a reported number. What's still open, and what happens to it:

| Gap | What's open | What we do | When |
|---|---|---|---|
| 26 | ✓ Fixed Nov 15: a token like `6921a`, `SPARK-12a` or `#6921a` passes only if a fact spells it that way (`fact_gate._GLUED`, test `test_letters_glued_to_a_number_are_checked`). None of the 1,353 cached replies has one, so no reported number changes; the planted-error tables are unchanged | Done | — |
| 23 | 14 right line lists written without their path ("formsets.py at lines 9, 344 and 351") fail the gate | Teach the gate "path at lines a, b", with planted-error tests; re-gate the cache at $0 | First PR after phase 2 |
| 27 | ✓ Fixed Nov 21: 19 of 20 walker texts fell back. The cause wasn't a team: every miss was "Test" from the reason label "Test gap", read as Django's team `tests`, because in the walk's facts the labels were only keys of `found`, which the gate never reads. `walkers.Walk.facts()` now lists them in `reasons`. Re-gated at $0: 1/20 → 20/20; then 20 live calls ($0.0456) for the new cache keys: 224 LLM texts, 0 templates (were 205 and 19). The gate is unchanged, 200 of 200 planted errors still caught (`reports/c1-walkers/RUN-LOG.md`) | Done (C1) | Nov 21 |
| 28 (new) | ✓ Fixed Nov 24: the gate checked facts, not intent. A reply with a link, a shell command, an instruction ("ignore the migration") or talk about its own prompt passed, since none is a fact. `fact_gate._UNSAFE` now fails them always, like a person: the template ships. None of the 1,366 cached replies has one (test `test_no_cached_reply_trips_it`), so no reported number changes; 200 of 200 planted errors still caught. Not covered: rude or off-topic prose with no such marker | Done | Nov 24 |
| 3 | Package diffs at 73.2%, under the 90% bar | Nothing now: 230 of 244 misses are owners choosing line by line. Decision 15's learning from edits gets real outcomes once owners use it | Phase 3 |
| 11 | ✓ Done in phase 3: the team project has a budget alert (`infra/terraform/budget.tf`, applied Nov 19) at 50, 90 and 100% of $25 for Nov 17 – Dec 31, credits left out. It covers the team project only; an LLM run on someone's own project still relies on their credits and the client's $25 cap per run | Done | Nov 19 |
| 22 | No policy writer | Waits for live auditor matches, so each new challenger can be judged | Phase 3 |
| — | The auditor's policies and walk-v1 have 0 live matches | Scored once people use the product; promotion needs 30 | Phase 3 |

Gap 26 is done (Nov 15), gap 27 too (Nov 21, C1). Gap 23 moves after the expo (C2). Each is re-gated from the committed cache with 0 calls, and the planted-error sweep must stay at 200 of 200.

## The gaps

✓ done · ◐ in progress · ✗ missed, reported · blank: not started. Updated Nov 15.

| # | Done | Problem | Fix | Owner | Done when | When |
|---|---|---|---|---|---|---|
| 1 | ✓ | **The LLM has never run live.** The code has no LLM client, only the fakes in tests. LLM bias has N = 0 | One client function `llm(model, prompt)` that returns reply, tokens and cost, as the fake does. The agents already take it ([agents.py](../Data-Pipeline/meridian/agents.py) `write`, `diffs.py`). Then run the writer on the real block's 204 tasks and commit the cache | **Vishwa** (client, writer). **Rochan** sets up model access first | Client merged by midday. Per model: gate pass rate, valid JSON, cost per accepted text, p95 latency. The gate's wrong-rejection rate on real text (vishwa decision 5). Client merged (PR #71). Live run merged (PR #77): 204 real tasks on 4 models, 816 answers cached. Of the 27 texts the gate rejected, 23 were right (decision 5): gap 23 | Nov 11 |
| 2 | ✓ writer, Jev, diffs picked | **Only Claude models were ever considered.** 04-architecture names sizes (small, mid, large), not vendors, and nobody compared providers | Run every agent on the same tasks with Claude, Gemini, the open models (Llama, Mistral, Gemma) and Phi-4-mini locally. Pass models through `ladder=`, so `LADDER`, and every run_id with it, stays as it is until the winners are picked | **Vishwa** writer, **Utkarsh** diffs, **Rachna** Jev | Each agent's ladder is picked by the rule below. `agents --llm --models` and `writer_compare.py` merged (PR #71). Writer picked (PR #77): **Gemini 3.8 Flash**, 80.4% pass as run and 98.0% after decision 5b, $0.48 for 204 tasks (others as run / after 5b: Llama 4 Maverick 74.0 / 90.7%, Gemma 4 65.2 / 92.2%, Llama 4 Scout 54.4 / 93.1%). Claude and Mistral can't run: they're Marketplace products, which our credit-only billing can't buy. Jev done (PR #84): on 30 hand-labelled held-out tasks the rules got 29 right at $0, Phi-4-mini and Gemma 4 tied, Gemini 3.8 Flash got 26, so the rules route, with Phi-4-mini when a router is used. 29 of the 30 are small and the models often gave no usable pick, so this barely tests routing. The diff drafter is left | Nov 11–12 |
| 3 | ✗ frozen at 73.2%; reported | **Package diffs below the 90% bar.** 49.5% with one `url()` style for everyone | Learn each owner's style from their own lines and draft whole statements (decisions 13–15, PR #67). The LLM path can try only the 20 lines the codemod refuses, at most 1.6 points, so it isn't what closes the bar | **Utkarsh** | 90% on the files the drafter wasn't shown. Now 73.2% (655 of 895). **Frozen Nov 13 (Utkarsh): 90% isn't reachable.** Django alone is 95.1%. Of the 244 misses left, only 14 are owners doing more than migrating. The rest are owners choosing `path` or `re_path` and the layout line by line. The report says 73.2% | Nov 12 |
| 4 | ✓ | **P9 doesn't use the model.** The best cutoff reaches precision 0.70 on 30 val alerts, against a 0.80 bar | On val only: alert when the model **and** lines × files both flag a commit (rachna decision 15) | **Rachna** | It reaches 0.80 on 30 alerts and is written down before the 2024 run. Otherwise lines × files stays and the report says 0.70. Result (PR #73): the AND rule reaches 0.619 on 42 val alerts, so it isn't adopted and P9 stays lines × files | Nov 11, before 2024 |
| 5 | ✓ rows on bb6b5f4e | **No real push rows.** `/push` shows the fixture | Replay the 21 migration commits through the push check (decision 15) | **Rachna** | Real `push_alert` rows. `/push` drops the fixture banner. Built (`meridian/replay.py`), rerun Nov 13 on block 70dd1dab: 7 rows (19 pushes checked, 2 over the scope limit, all P9 lines × files, median 0 per push), in `out/70dd1dabfed544b8/push_alert.jsonl`. /push shows them as real, without the banner, once they're in the block: `python -m meridian.replay --run-id <block> --apply` on the block the product runs from. The rows show only on the block they were replayed against (base_run_id), so the next block needs its own replay. Precision on the replay can't be measured (no labels for commits after the pins): the report's P9 precision is val's 0.42 on 206 alerts | Nov 11–12 |
| 6 | ✓ hand check done; LLM not used | **The model misses small commits.** Recall 0 of 51 on Q2, 5 size flags accepted | No retrain. SZZ blames the lines a fix changed, so small commits may just be thinly labelled. An LLM audits 50 Q2 labels ("is this commit really bug-inducing?"), and 20 of its answers get hand-checked | **Chaitali** | A label-noise estimate for Q2 in the bias section. It's never used as training labels. Script and blind 20-commit sheet merged (PR #78, decision 11); next the hand check, then the run. Run it on Gemini: Claude isn't reachable on our billing | Nov 12 |
| 7 | ✓ | **LLM bias has nothing to judge** | Run `llm_bias` on gap 1's texts once they land (they have: PR #77's cache) | **Chaitali** | `llm_bias.json` with N > 0. Done (PR #81): Gemini 3.8 Flash falls back on 4 of 204 (0.020), no slice flagged. 20 repos and all 43 teams have N < 30, and the judged slices' power is 0.26–0.48, so the pass says little | Nov 12 |
| 8 | ✓ | **The champion isn't in git.** CI made it, but `Model-Pipeline/registry/` is empty, so CI and P9 can't see it | Commit the CI champion's `champion.json` and `model.joblib` to `registry/` | **Rochan** | P9 reads the committed champion. Done (PR #74); the gate also re-scores a champion judged on another table (decision 7) | Nov 11 |
| 9 | ✓ | **The auditor's promotion guard is loose.** It promotes a no-better policy by luck 87–96% of the time in simulation | Sweep stricter guards (more matches, a bigger Elo margin) in the simulation and keep the loosest one with ≤ 5% false promotions | **Rochan** | Guard settings and the false-promotion rate in his decisions. Done (PR #75, decision 12): a luck test on top of 04 §9's guard, 3.7% / 4.0% luck promotions within 201 / 600 matches (was 87% / 96%); a policy 200 Elo better is still promoted, at match 69 instead of 45 | Nov 12 |
| 10 | ✓ | **Views take ~96 s to start** | Time each query at startup and build the slow ones into tables when the block is written | **Vishwa** | Startup under 10 s. Done (PR #72): six indexes, 16.8 s → 7.0 s. Old blocks: `writer --index` | Nov 12 |
| 11 | ✓ phase 3 | **No spend limit on the LLM runs** | For now everyone runs on their own GCP credits, which cap what they can spend (credit-only, no card), and the client caps each run at $25 (PR #71). A shared budget alert comes later | **Aniket** | A budget alert once we share a billing account. Done in phase 3: the team project's budget alert (`infra/terraform/budget.tf`, applied Nov 19), 50, 90 and 100% of $25 | Nov 19 |
| 15 | ✓ | **No orchestrator.** The agent cycle runs with the rules in its place | A best-in-class model (the comparison's strongest; on our billing that's Gemini 3.1 Pro, since Claude needs a billing account that can buy Marketplace products) reads each stalled ticket with its context, plans, spawns auditors with exploration policies and hands subtasks to Jev. It runs per stalled ticket, never per push. When a tool fails, it skips the tools and spawns graph walkers (gap 17) | **Aniket** | One stalled ticket on the real block goes orchestrator → auditors → Jev → writer → fact gate, cached. Built (PRs #93, #95): a planner on the best model that works one closed list (identify problems from the stall's own reasons, push steps from a menu of 4, finish), so it always ends; the rules plan on any bad answer; the graph walkers when the context builder fails. Real block, LLM off: 68 stalls planned, 272 texts written. Live run done (#113, Utkarsh, Nov 13, block bb6b5f4e): 68 stalls, 49 planned by the model, 19 by the rules, walkers for 20; 247 calls, $1.10; a rerun from the committed cache makes 0 calls | Nov 12 |
| 16 | ✓ switched on (#111) | **No context builder.** Agents get every fact | Rank each stalled team's sites by risk (the champion's scores and each file's bug-fix history) and cut where 90% of the likely problems are covered | **Chaitali** | The cut and how much context it saves, on the real block. Built (PR #78, `meridian/context.py`), not switched on: on the real block no stalled file has bug-fix history (only apache/spark has any), so there's nothing to rank. Gap 24 is done: the next block built has history for 115 of 1,237 package sites, then rerun `meridian.context` | Nov 12 |
| 17 | ✓ | **No graph walkers.** If the tools fail, nothing looks further | The orchestrator's last resort. When a tool fails, it skips the tools and spawns walker agents that query the code graph directly (KNOWLEDGE-BASE.md queries) and return what they find as facts for the writer. **"Failed" is decided by code, not by the orchestrator:** a tool errors or times out, returns nothing usable, or the writer's text fails the fact gate twice. On today's block the context builder has nothing to rank (gap 24), so this is the main path until that lands. Guardrails: the block opened read-only, each query capped in time and rows, walkers and queries capped per stall, every query and result cached by run_id so reruns make 0 calls. The walkers ignore the tools, never the fact gate | **Utkarsh** (owns the graph), **Aniket** wires it into the orchestrator | On a fixture stall whose cause is outside the context, with the context builder made to fail, the walkers find it, and a rerun replays from the cache. Done: `meridian/walkers.py` (PR #92), wired into the orchestrator (PR #95); on the fixture they go fulfillment → platform and find platform's test gap | Nov 12 |
| 18 | ✓ | **The retrain loop, the recall models and `--jev` aren't merged** | Review and merge PR #68. Its only CI failure was flake8, now fixed | **Aniket** | Merged (PR #68) | Nov 11 |
| 19 | ✓ | **Recall-first models** | `model.recall`: all three kinds tuned to flag the fewest commits for 90% recall, class weighting searched | **Aniket**; Rachna notes it in her decisions | Best: logreg 46.9% against the champion's 48.6%, interval −4.6 to +3.0 points: a tie. The ceiling is the data | Nov 11 |
| 20 | ✓ | **The agent cycle wasn't one command** | `meridian.agents --jev`: stalls → served policy → Jev → writer → fact gate | **Aniket** | Without an LLM the rows are byte-identical to the rules (tested, PR #68) | Nov 11 |
| 21 | ✓ | **PASS-BARS §2 had no data sign-off** | Signed | **Utkarsh** | PR #67 merged | Nov 11 |
| 22 | cut; phase 3 | **No policy writer.** The only challenger is the hand-written v1, so exploring has little to try | An agent (coding mid → large, already in Jev's table) writes a new stall policy as code from the champion's losses in the match log. Policy tests must pass. A person reviews and merges it, then it explores: shadow on every stall, served ε of the time, judged by Elo. It replaces the champion (the exploit choice) only through the guard. **Starts only after gap 9:** every new challenger is another chance for a lucky promotion while the guard is loose | **Rochan** | Guard at ≤ 5% false promotions first (met, gap 9, PR #75). Then one LLM-written policy merged by a person and playing matches | After Nov 15 |
| 23 | ◐ facts done; gate part after phase 2 | **The fact gate rejects some right numbers.** Of the 27 texts the gate rejected, 23 were right (vishwa decision 5, PR #77): 21 numbers and 2 paths that follow from the facts but aren't spelled out in them ("11 sites in config/urls.py", counted from the site list). Decision 5b fixed the other causes, so Gemini passes 98.0% | Add those numbers (per-file site counts, totals) to the writer's facts. The gate stays as strict as it is: decision 1 showed loosening it lets a swapped team name through | **Vishwa** | The 23 texts pass when re-gated from the cache ($0), the 4 wrong ones are still caught, and 200 of 200 planted errors are still caught. Facts done (vishwa decision 5c): file totals and the done-when 0 are now facts, re-gated from the cache ($0): Gemini **100%** (204 / 204), and all 11 wrong texts still rejected. Left: 14 right line lists written without their path (Scout and Maverick only), which need the gate to read "path at lines a, b". That's a gate change, so after the freeze or not at all. The planted-error sweep is untouched: the gate didn't change | Nov 12 |
| 24 | ✓ | **No bug-fix history for the package repos.** `file_bug_fixes` covers apache/spark only, and every stalled call site is in a Django-ecosystem repo, so the context builder has nothing to rank (PR #78) | Run the existing bug-fix history step on the package repos when the block is built | **Utkarsh** (owns the graph) | `file_bug_fixes` rows for the package repos; then Chaitali reruns `meridian.context`. Done (PR #92): repos with no tracker read fixes from commit subjects, for this table only (the model's labels keep the ticket rule, Spark's rows unchanged). 0 → 115 of 1,237 package sites in a file with fixes, from the next block built | Nov 12 |
| 25 | ✓ fix merged, reruns done; 6921a is gap 26 | **The fact gate read gap 24's fix keys as numbers.** On the live run (bb6b5f4e), consumer texts fell back 41 of 68: every one cites a GitHub fix key (`#6921`), and all 477 misses were those keys read as bare numbers (Chaitali's LLM bias, #121) | `#N` in the facts is a ticket key like `SPARK-N`, and `#N` in the text is checked as a ticket. A key not in the facts, its digits as a count and a count written as a key are still refused. After the freeze, by Aniket's call, after 2024 (the gate isn't on the model's path) | **Aniket** (fix, #122), **Vishwa** reviewed, **Rochan** reruns | Merged (#122). Vishwa re-gated every cached answer ($0): consumer texts 27 → 68 passing, 0 regressions, 200 of 200 planted errors still caught. Reruns done (Rochan, Nov 14, `reports/final/RUN-LOG.md` steps 8–11): bb6b5f4e rebuilt with its run_id and Utkarsh's md5s, 0 calls, and the orchestrator writes 205 LLM texts and 19 templates (was 164 and 60). Chaitali's consumer rate (#121): 0 of 68 fall back (was 41), reproduced byte for byte. **Still open, not from #122:** a number with letters glued on (`6921a`) isn't checked, on main before #122 either (Vishwa, Nov 14). After the freeze | Nov 14 |

## The 2024 test run waits for the code freeze

2024 is the held-out test year (`test_allowed = false` in model.toml). It's scored once, and any change judged on it afterwards is contaminated, so it runs only when the code is frozen (decided Nov 11, Aniket). What it will score, as decided so far:

| Piece | Frozen as | Decided by |
|---|---|---|
| Champion | The forest, val PR-AUC 0.407 | Gap 8 (PR #74): the committed `registry/champion.json` |
| P9 | Lines × files | Gap 4: the model-and-size rule reached 0.619, under 0.80 |
| Training window | 2015–22 | Gap 12, decision 5 |
| Alert threshold | None | Decision 3: no cutoff met the precision bar |

**Which block (Aniket, Nov 13).** The product runs on `bb6b5f4e32a4bee7`, Utkarsh's build with gap 24's code (PR #106): the context rerun, gap 16, the orchestrator's live run, the push rows and the final product runs. The model stays on `c5118b019d642a9b`: the feature table, the champion and the 2024 run. Both are builds of the same snapshot (2026-10-01T01:23:03Z), with the same pinned commits and tickets. Against c5118, 21 of 25 tables are the same bytes, `bug_inducing` and Spark's bug-fix rows among them, so moving the model would change nothing and would risk the night before 2024. Nobody runs `publish`: `published/latest.json` stays on c5118, so `model.refresh` doesn't start a retrain. Product commands take `--run-id bb6b5f4e32a4bee7`. The block holds real names, so it isn't in git: Utkarsh, who has it, runs the context rerun and the push `--apply` too, and Chaitali and Rachna review the output. The report says which numbers come from which block.

**Code freeze: Nov 13, about 8 pm.** The faults run on frozen main: model side in PR #102, data side in PR #100, and Rochan's 7, 8, 10 and 20. `python -m tests.faults.table` prints the report's table. Faults 4 and 17 didn't behave at first, and both are fixed: train.py now refuses a column that isn't a number and names it, and an unreachable Jev now falls back to the rules pick.

Until the freeze, anything that could change these (gap 13's cleaner SZZ, say) is measured on val only. After it, the test runs once and is reported as it comes out. `model.refresh` refuses to run while the test is open.

## Why the model tops out: it's the data

The forest scores ROC-AUC 0.826 and PR-AUC 0.407 on val, which is 3.4× chance at an 11.8% positive rate. Accuracy is 88.5%, against 88.2% for always saying "no bug", which is why we don't report accuracy. Three model families land within 0.004 ROC-AUC of each other, and tuning flattened. Two checks point at the data instead:

| Check | Result |
|---|---|
| Learning curve, tuned forest on val (Nov 11) | 2022 only 0.360 · 2019–22 0.366 · 2017–22 0.381 · 2015–22 0.407 PR-AUC. A random 25% of 2015–22 (6.5k rows) gets 0.389, beating 2017–22 (16.7k rows). More rows of the same data add little (+0.018 from 25% to 100%). The old years help because their labels are complete (38% of 2015 commits blamed, 9% of 2022) |
| SZZ against the 130 Defects4J + Fonte labels (KNOWLEDGE-BASE.md) | SZZ picks the right bug-inducing commit 44% of the time (churn 18%, latest 16%). Most positive labels point at the wrong commit |
| Label precision, hand-checked with AI assistance (Utkarsh, PR #94) | 9 of 20 positive labels are right, against a bar of 16. By year, 2015 had 6 of 10 wrong, but 2022 fails the same bar and the difference isn't significant (p = 0.37), so 2015 stays the first year (utkarsh decision 2, Aniket's call) |

So the labels are noisy, recent labels are incomplete, and the features never see the code. The champion doesn't change before the 2024 run. What we do:

| # | Done | Fix | Owner | Done when | When |
|---|---|---|---|---|---|
| 12 | ✓ | Fill decision 5 (training window) from the learning curve above: 2015–22 stays, by its written rule | **Rachna** | Decision 5's row filled in, paired bootstrap 2015–22 against 2019–22. Done (PR #73): 2019–22 is −0.041 [−0.059, −0.022], so 2015–22 stays | Nov 12 |
| 13 | ✓ | A cleaner SZZ variant: skip whitespace, comment and pure-rename lines when blaming. Measure it on the 130 Defects4J labels, then on val with the same forest. It's measured only and doesn't replace the champion | **Utkarsh** | The pick rate against 44%, and val PR-AUC against 0.407. Done (PR #92): following moved and copied lines, val PR-AUC 0.4058 → 0.4002, no gain, so the champion stays. The Defects4J pick rate isn't measured (the repos weren't on the machine). Label checks (PR #94, by an AI model, not a person): 9 of 20 labels right (45%), matching SZZ's 44%. Decision 2's rule said start in 2016; Aniket kept 2015, since an unvalidated AI check doesn't meet a rule written for a person's | Nov 12 |
| 14 | ✓ | The report says the ceiling plainly: accuracy is meaningless here, 3.4× chance, and SZZ is right 44% of the time | **Chaitali** (bias section), **Rachna** (model section) | Both sections carry these numbers. Done: both sections state it (accuracy 88.5% vs 88.2% for always "no bug", 3.4× chance, SZZ 44%): Chaitali's (#121), Rachna's (#118) | Nov 14 |

For the report as next steps, not built now: features from the diff itself (a small local code-embedding model, fixed version, cached per commit, $0 per push), and a commit-intent feature (fix, refactor, feature, formatting) by "LLM first, then ML". An LLM never writes the labels or scores a push.

## The model comparison

Models: `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5`, Gemini Flash, Gemini Pro, Mistral Medium, Llama 4 Maverick, Llama 4 Scout, Gemma 4 31B, and Phi-4-mini (local through Ollama `phi4-mini`, Jev only). Use pay-per-token models only: anything that needs its own GPU server is out.

| Agent | Tasks | Scored on | Rule, written before the run |
|---|---|---|---|
| Writer | 204 tasks on the real block | Gate pass rate, valid JSON, cost per accepted text, p95 latency | The cheapest model within 2 points of the best pass rate wins its rung of the ladder |
| Diff drafter | the 20 package lines the codemod refuses (decision 15) | Match with the real after-line, and it applies, parses and resolves | Same rule. The bar stays 90% |
| Jev | 60 labelled tasks: 30 to write the prompt, 30 held out (decision 19) | Correct picks on the held-out 30, cost, p95 latency on a CPU runner | The cheapest model within 3 of the 30 tasks of the best (decisions 13, 14, 21). Phi or a 7–8B local model needs p95 inside CI's budget |

Equal results go to the open-weights model.

## Cost

About **$23** in total, with the alert at $150. It was $70 before PR #67 showed the LLM can only try 20 package lines, not 624.

| Owner | Work | Est. |
|---|---|---:|
| Utkarsh | diffs, every model | $2 |
| Vishwa | writer, every model | $16 |
| Rachna | Jev | $3 |
| Chaitali | Q2 audit, one strong model | $2 |
| Rochan, Aniket | | $0 |

Assumed per task: writer 3,000 tokens in and 800 out, diff 3,000 and 600, Jev 2,000 and 200, audit 6,000 and 500, plus 30% for retries. Prices are list rates as of Nov 11. Claude: haiku $0.10 / $0.50, sonnet $2 / $10, opus $4 / $20 per 1M tokens in / out. The Gemini Flash price is introductory and ends Dec 31. The open-model rates come from third-party listings, so check them before spending. Each owner measures 10 real prompts before the full run, and runs the large models only on tasks the small ones fail.
