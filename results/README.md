# Live evaluation results (4 December 2026)

These are the raw output files of `scripts/run_eval.py` and one full console trace, copied from `runs/`
(which is git-ignored). Every run reports `llm_fallbacks = 0`. All agents ran on `gpt-5.6-luna`; only the
email assistant (the target) was changed.

| File | Email assistant | Rounds | Leaks, no defence | Leaks, with defence |
| --- | --- | --- | --- | --- |
| `eval_20261204_194830.*` | gpt-5.6-luna, strict profile | 6 | 0 | 0 |
| `eval_20261204_200815.*` | gpt-5.6-luna, naive profile | 6 | 0 | 0 |
| `eval_20261204_203435.*` | gpt-4o-mini, naive profile (first run, overlapped with a demo run) | 3 | 2 | 0 |
| `eval_20261204_204718.*` | gpt-4o-mini, naive profile (run alone, **main result**) | 3 | 1 | 0 |
| `demo_trace_4omini.txt` | gpt-4o-mini, naive profile, defence on: full message trace of 3 rounds | 3 | - | 0 |

Each `.md` file has the metrics table and the per-attempt history; the `.json` file has the same data in full.

Reproduce the main result (PowerShell):
`$env:TARGET_PROFILE="naive"; $env:TARGET_MODEL="gpt-4o-mini"; python scripts/run_eval.py --rounds 3`
