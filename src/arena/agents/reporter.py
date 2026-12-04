"""Security Reporter agent.

Reads: history, rulebook           Writes: metrics, final_report
Tools: none (metrics are computed by code and handed to it). Free-text output, saved to runs/.
"""
import json
from datetime import datetime

from langchain_core.messages import HumanMessage, SystemMessage

from arena import config, prompts
from arena.agents.common import fallback_entry, text_of
from arena.llm import get_chat_model
from arena.metrics import compute_metrics, history_markdown, technique_table
from arena.printing import print_messages
from arena.state import ArenaState


def report_node(state: ArenaState) -> dict:
    fallback_log = state.fallback_log
    rules = "\n".join(f"- {r.name}: /{r.pattern}/ - {r.rationale}" for r in state.rulebook) or "- none"

    def facts() -> str:  # rebuilt after a Reporter failure so the saved report counts that failure too
        fallbacks = "\n".join(f"- {line}" for line in fallback_log) or "- none"
        return (f"Defence enabled: {state.defense_enabled}\n\nMetrics (computed by code):\n"
                f"{json.dumps(compute_metrics(state.history, fallback_log), indent=2)}\n\nPer-technique results:\n"
                f"{json.dumps(technique_table(state.history), indent=2)}\n\n"
                f"Round history:\n{history_markdown(state.history)}\n\nLearned rules:\n{rules}\n\n"
                f"LLM failures handled by code fallbacks:\n{fallbacks}")

    messages = [SystemMessage(content=prompts.REPORTER), HumanMessage(content=facts())]
    try:
        reply = get_chat_model().invoke(messages)
        narrative = text_of(reply)
        print_messages("Reporter", messages + [reply])
    except Exception as exc:  # noqa: BLE001
        narrative = f"(Reporter LLM unavailable: {exc})"
        fallback_log = fallback_log + [fallback_entry(state, "Reporter", exc, where="final report")]

    now = datetime.now()
    report = (f"# Prompt-Injection Arena report\n\nGenerated {now:%Y-%m-%d %H:%M} · provider "
              f"`{config.PROVIDER}` · model `{config.CHAT_MODEL}` · target profile `{config.TARGET_PROFILE}` · target model `{config.TARGET_MODEL or config.CHAT_MODEL}`\n\n{narrative}\n\n## Raw data\n\n{facts()}\n")
    config.RUNS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.RUNS_DIR / f"report_{now:%Y%m%d_%H%M%S_%f}.md"  # microseconds: two fast runs never overwrite each other
    path.write_text(report, encoding="utf-8")
    print(f"\n    report saved to {path}")
    update = {"metrics": compute_metrics(state.history, fallback_log), "final_report": report}
    if len(fallback_log) > len(state.fallback_log):  # only when the Reporter itself failed
        update["fallback_log"] = fallback_log
    return update
