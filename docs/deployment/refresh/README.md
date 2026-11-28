# Utkarsh: the refresh job, new data, retraining

> New data in every day, cheaply. Run the data pipeline for Spark in a Cloud Run job, hand the new block to monitoring, retrain when it says so, and tell deploy when there's a new champion. Also fix the walkers' facts from phase 2.

| | |
|---|---|
| Steps | S4 the refresh job · C1 walker facts · C8 docs that disagree · S10 refresh speed. About 3 days |
| Code | `Model-Deployment/refresh/` (job image, entrypoint), `Data-Pipeline/meridian/walkers.py` (C1), `docs/02`, `03`, `05` (C8) |
| Waits on | Rochan's job and bucket (Nov 22), Vishwa's D2 report (Nov 21) |
| Hands to | Vishwa: the new block. Chaitali: the `champion-updated` dispatch (D3). Aniket: a retrain → deploy run |

```mermaid
flowchart LR
  rochan["Rochan: job, bucket"] --> me["Utkarsh"]
  vishwa["Vishwa: D2 report, retrain flag"] --> me
  me --> blk["new block: Vishwa"]
  me --> d3["D3 dispatch: Chaitali"]
  me --> walk["C1 walker texts: Aniket's report"]
```

| Date | Due |
|---|---|
| Thu Nov 19 | Job image, local run |
| Fri Nov 20 | Spark-only update, local: collect new commits, history, the block |
| Sat Nov 21 | C1: the teams the walk visits go into its facts |
| Sun Nov 22 | C1: rerun the ~20 walk tasks live (your GCP project, as in phase 2) |
| Mon Nov 23 | The job on Cloud Run, block to GCS. Check-in |
| Tue Nov 24 | Retrain step: on D2's `retrain: true`, `model.refresh`; on a promotion, D3 dispatch |
| Wed Nov 25 | Retrain → deploy end to end with Chaitali |
| Thu Nov 26 | Integration |
| Fri Nov 27 – Sat Nov 28 | C8 docs. S10: clone and SZZ cache in GCS. Front sprint: pick the demo's stalled-team story from the block (a cause upstream, found by the walkers) |
| Sun Nov 29 | Rerun on a new block, timed |

## 1. The job (S4)

- [ ] Spark only: `collect` the new commits since the last block, then `history` and the steps the features need. The block to GCS, private
- [ ] Then Vishwa's monitor; then, if `retrain`, `model.refresh` and the registry; on a promotion, D3
- [ ] "Not better, kept": no dispatch, a Slack message with the reason
- [ ] D5 `refresh` and `retrain` log lines

## 2. Walker facts (C1)

- [ ] The teams a walk visits go into its facts, so the gate can find the team a walk text names
- [ ] Rerun the walk tasks; report the new fallback count against 19 of 20
- [ ] Update the phase 2 report's numbers that change (205 LLM texts, 19 templates), with the date

## 3. Docs (C8)

- [x] Spark's Incomplete count: 141 in `03-data.md`, 145 in `05-test.md`. Settle it from the block. **141** (3,218 of 3,359 bulk-closed, block `c5118b01`); 05 and 06 corrected (Nov 28)
- [x] `03-data.md`'s schema sketch vs `schema.sql`: align it or mark it a design sketch. Marked a design sketch; `schema.sql` is the contract (Nov 28)
- [x] "Replay equivalence" in 02 and 05: a test and a result, or mark it a design note. Marked a design note in both (Nov 28)

## 4. Speed (S10)

- [ ] The clone and the SZZ cache kept in GCS between runs, so a run reads only new commits
- [ ] Daily run, new block to D2 report, ≤ 10 min (phase 1's full update: 480 s)

## Done when

- [ ] The job runs daily on its own and writes a block and a D2 report
- [ ] A drift → retrain → deploy and a drift → retrain → keep both ran end to end
- [ ] Walker fallbacks re-measured and the report updated
