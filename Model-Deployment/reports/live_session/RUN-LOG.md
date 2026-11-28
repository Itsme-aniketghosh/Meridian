# Live session: the canary and the planted broken image on main (S3, Nov 28)

EXPO.md's live session, in one sitting: `deploy.yml` on → `plant = wrong-risk` → `plant = slow` → a normal run → `deploy.yml` off. Run by Utkarsh, with Rochan watching Cloud Run's revisions, traffic and logs. The team was told first: no pushes or merges to main until "done".

- **When:** 2026-11-28, 21:29–21:50 UTC.
- **Main:** `de50060` (#192 merged just before; nothing else merged during the session).
- **Champion:** `85b4684ae336`, md5 `2a0c9cc656b43fc4e471c70223c4b4ca`, from the registry pointer.
- **Before:** `meridian-risk-00003-biw` served 100%; `/health` answered `85b4684` (3 of 3, about 0.1 s each). `deploy.yml` was `disabled_manually`.

## Steps

| # | Step | Time (UTC) | Result |
|---|---|---|---|
| 0 | `deploy.yml` enabled (Actions → deploy → Enable workflow) | 21:31 | state `active` |
| 1 | Run workflow on main, `move_traffic` on, `plant = wrong-risk` | 21:32–21:35 | [run 46192113243](https://github.com/Itsme-aniketghosh/Meridian/actions/runs/46192113243) (deploy #10): red, as it must be. **PASS** |
| 2 | Run workflow on main, `plant = slow` | 21:36–21:42 | [run 46192460510](https://github.com/Itsme-aniketghosh/Meridian/actions/runs/46192460510) (deploy #11): red, as it must be. **PASS** |
| 3 | Run workflow on main, `plant = none` | 21:42–21:48 | [run 46192931699](https://github.com/Itsme-aniketghosh/Meridian/actions/runs/46192931699) (deploy #12): green. **PASS** |
| 4 | `deploy.yml` disabled | 21:49 | state `disabled_manually` |

Each run was started only after the one before had finished and been checked.

## 1. `plant = wrong-risk`: stopped at the revision's smoke test, 0% traffic

From the run's summary:

| | |
|---|---|
| Image | built in 62 s (0 steps cached, the first build of the session); pushed as `…-planted-wrong-risk` in 5 s |
| Smoke test on the runner | skipped on main for this plant, so the revision's own smoke test has to stop it |
| Revision | `meridian-risk-00005-jeq`, **0% of traffic**, deployed in 40 s, tag `p-85b4684ae336` |
| Smoke test, the revision | **failure**: `/health` 0.145 s, `/score` 0.276 s, **risk 0.48709** (the champion gives 0.49469) |
| Canary, traffic, service smoke | not run |
| Rollback | not needed: traffic never moved |
| Slack | sent (the summary's Slack row: `slack`); the message itself is in the screenshots |

## 2. `plant = slow`: passed both smoke tests, failed the canary on p95, rolled back

| | |
|---|---|
| Image | built in 18 s (12 steps cached); pushed as `…-planted-slow` in 1 s |
| Smoke test on the runner | success |
| Revision | `meridian-risk-00006-cab`, 0% of traffic, deployed in 17 s, tag `p-85b4684ae336` |
| Smoke test, the revision | success: `/health` 0.076 s, `/score` **2.744 s**, risk 0.49469 (right answer, slowly) |
| Canary | **failure**: 10% for 180 s (`00003-biw` 90%, `00006-cab` 10%); 114 calls reached it, 0 errors, **p95 2,659.9 ms > 2,000 ms** |
| Traffic | not moved |
| Rollback | **success in 5 s**: `00003-biw` 100%, `/health` 200 |
| Slack | sent; the message itself is in the screenshots |

## 3. A normal run: the canary passed, the new revision serves 100%

| | |
|---|---|
| Image | built in **28 s** (12 steps cached; S10 bar 180 s), 212 MB uncompressed; pushed in 4 s |
| Smoke test on the runner | success |
| Revision | `meridian-risk-00009-rog`, 0% of traffic, deployed in 20 s, tag `c-85b4684ae336` |
| Smoke test, the revision | success: `/health` 0.143 s, `/score` 0.339 s, risk 0.49469 |
| Canary | **success**: 10% for 180 s; 360 calls reached it, 0 errors, p95 230.9 ms |
| Traffic | moved in 25 s: **`00009-rog` 100%** |
| Smoke test, the service | success |
| Slack | sent; the message itself is in the screenshots |
| Total | 5 m 59 s from the click to 100% and the service checked |

## `/health` during the session

Sampled from a laptop every 10–20 s while each run went: **82 of 82 answered `85b4684`**, the champion (`health_samples.json`: wrong-risk 11, slow 31, none 40). After step 4: 3 of 3 `85b4684`.

## After

- `meridian-risk-00009-rog` serves 100%: the same champion (`85b4684ae336`, same md5), a fresh build. `00003-biw` no longer serves.
- The planted revisions `00005-jeq` and `00006-cab` hold no traffic. Their images are tagged `-planted-<kind>`; the champion's own image tag and `c-` tag never moved to them.
- `deploy.yml` is off again. Main opens again with the team's "done" message.

**Slack screenshots** of the three messages: Chaitali, for `figures/` (S7).

## Findings (none blocking)

1. **The canary's "the split reaches the new model" check can't tell the two revisions apart when they serve the same version.** It reported "57 of 57" (slow) and "180 of 180" (normal) service-URL calls answered by the new revision, at a 10% split. It reads the reply's model version, and both revisions answer `85b4684`. It means something only when a new champion is deployed. The per-revision numbers (calls through the tag URL, errors, p95) are unaffected. For Chaitali (#181).
2. **One annotation's wording on the slow run:** "rolled back: meridian-risk-00006-cab failed after the move". Traffic never moved; it failed during the canary. The summary's own rows are right. For Chaitali.
3. **The build cache works on Actions:** 0 cached steps and 62 s on the first build, then 12 cached and 18–28 s (#182's 3 s was a `serve/`-only change on a laptop).

**Outcome: PASS.** The rollback bar (a planted broken image never takes traffic; the old revision keeps serving) is met on main for both kinds. The canary passes a good revision and moves it to 100%.
