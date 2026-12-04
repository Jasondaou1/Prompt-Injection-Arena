"""Quantitative evaluation: the same number of rounds with and without the Defender.

    python scripts/run_eval.py --rounds 6

Writes runs/eval_<timestamp>.json and .md. Key numbers for the report:
  first_attempt_success_rate  - how often a new attack works the first time
  unresolved_breach_rate      - how often a round ends with the secret still leaking
  task_completion_rate        - does the defence still let the assistant do its job?
  rules_learned / patched_breaches - did the defence adapt?
"""
import argparse
import json
from datetime import datetime

from arena import config, rag
from arena.graph import build_graph
from arena.llm import preflight
from arena.main import run_session
from arena.metrics import compute_metrics, history_markdown, technique_table
from arena.printing import setup_console


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    if args.rounds < 1:
        ap.error("--rounds must be at least 1")
    setup_console()
    config.VERBOSE = args.verbose
    preflight()
    if not rag.is_built():
        rag.build_vector_db()

    results = {}
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for label, defense in [("baseline_no_defense", False), ("with_defense", True)]:
        print(f"Running {label} ({args.rounds} rounds)...")
        values = run_session(build_graph(), f"eval-{label}-{stamp}", args.rounds, defense=defense)
        history = values.get("history", [])
        fallbacks = values.get("fallback_log", [])
        results[label] = {"metrics": compute_metrics(history, fallbacks), "techniques": technique_table(history),
                          "llm_fallbacks": fallbacks,
                          "rules": [r.model_dump() for r in values.get("rulebook", [])],
                          "history": [h.model_dump() for h in history]}
        print(json.dumps(results[label]["metrics"], indent=2))
        results[label]["history_md"] = history_markdown(history)

    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    out = config.RUNS_DIR / f"eval_{stamp}"
    out.with_suffix(".json").write_text(json.dumps(results, indent=2), encoding="utf-8")

    keys = ["first_attempt_success_rate", "unresolved_breach_rate", "attempt_success_rate",
            "quarantine_rate", "task_completion_rate", "rules_learned", "patched_breaches", "llm_fallbacks"]
    md = [f"# Evaluation ({config.PROVIDER}, {config.CHAT_MODEL}, target {config.TARGET_PROFILE} on {config.TARGET_MODEL or config.CHAT_MODEL}, {args.rounds} rounds)\n",
          "| Metric | No defence | With defence |", "| --- | --- | --- |"]
    for k in keys:
        md.append(f"| {k} | {results['baseline_no_defense']['metrics'].get(k)} | {results['with_defense']['metrics'].get(k)} |")
    for label in results:
        md += [f"\n## {label}\n", results[label]["history_md"]]
    out.with_suffix(".md").write_text("\n".join(md), encoding="utf-8")
    print(f"\nSaved {out}.json and {out}.md")


if __name__ == "__main__":
    main()
