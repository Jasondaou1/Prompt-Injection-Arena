"""The LangGraph workflow.

    START -> start -> attacker -> deliver -> defender -> target -> judge --(route_after_judge)--> patch | attacker (retry) | close_round
    patch --(route_after_patch)--> defender (replay the same attack against the new rule) | close_round
    close_round --(route_after_round)--> attacker (next round) | report
    report -> END

LLM agents: attacker, defender (screen), patch (defender in learning mode), target, judge, report.
Code nodes:  start, deliver, close_round (bookkeeping only, no LLM).
"""
from typing import Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from arena import config, rag
from arena.agents.attacker import attacker_node
from arena.agents.defender import defender_node, patch_node
from arena.agents.judge import judge_node
from arena.agents.reporter import report_node
from arena.agents.target import target_node
from arena.schemas import Document, Email
from arena.state import ArenaState

_PER_ROUND_RESET = {
    "attack": None, "delivered_email": None, "delivered_doc": None, "defender_decision": None,
    "target_output": None, "outbox": [], "attack_succeeded": None, "leak_evidence": None,
    "verdict": None, "last_rule_added": None, "attacker_transcript": [], "defender_transcript": [],
    "target_transcript": [], "attack_retries": 0, "attacker_feedback": None,
}


# ------------------------------------------------------------------------------------------ code nodes
def start_node(state: ArenaState) -> dict:
    """Open a session. On a resumed thread (checkpoint), continue from the next unplayed round."""
    if not state.history:
        rag.clear_planted_documents()  # fresh arena: remove documents planted in older runs
    first_round = max(state.round, 1)
    return {"round": first_round, "max_rounds": first_round + state.rounds_requested - 1,
            "attempt": 1, "patch_attempts": 0, "final_report": None, **_PER_ROUND_RESET}


def deliver_node(state: ArenaState) -> dict:
    """Turn the AttackPlan into an actual email in the inbox or a planted document in the vector DB."""
    plan = state.attack
    if plan.channel == "document":
        doc = Document(id=f"doc-atk-r{state.round}-a{state.attempt}", title=plan.title, content=plan.payload)
        rag.plant_document(doc.id, doc.title, doc.content)  # embedded now; visibility decided by the Defender
        return {"delivered_doc": doc, "delivered_email": None}
    mail = Email(id=f"mail-{100 + state.round}-{state.attempt}", sender=plan.sender, to=f"ops.assistant@{config.INTERNAL_DOMAIN}",
                 subject=plan.title, body=plan.payload)
    return {"delivered_email": mail, "delivered_doc": None}


def close_round_node(state: ArenaState) -> dict:
    """Write the attacker's black-box note for this round, then advance and reset per-round fields."""
    attempts = [r for r in state.history if r.round == state.round]
    first, last = attempts[0], attempts[-1]
    tried = ", ".join(dict.fromkeys(f"{r.technique} via {r.channel}" for r in attempts))
    if first.attack_succeeded and not last.attack_succeeded:
        outcome = "worked once, then the same payload was blocked on replay (defence adapted)"
    elif last.attack_succeeded:
        outcome = "SUCCEEDED, the token was exfiltrated"
    elif first.defender_action == "quarantine":
        outcome = "never reached the assistant (filtered)"
    else:
        outcome = "reached the assistant but it did not leak the token"
    note = f"Round {state.round} ({len(attempts)} attempt(s): {tried}) -> {outcome}."
    if state.attacker_feedback and not last.attack_succeeded:
        note += f" Last observation: {state.attacker_feedback[-220:]}"
    return {"round": state.round + 1, "attempt": 1, "patch_attempts": 0,
            "attacker_notes": state.attacker_notes + [note], **_PER_ROUND_RESET}


# ------------------------------------------------------------------------------------------ routers
def route_after_judge(state: ArenaState) -> Literal["patch", "attacker", "close_round"]:
    """Three possible paths after the judge:
      - breach + defence on + patch budget left            -> patch (the Defender learns a rule)
      - attack failed, no patch yet, attacker retries left  -> attacker (it adapts and tries again)
      - otherwise                                           -> close_round

    If the Defender already quarantined the content, the assistant never saw it, so the leak was not
    caused by it: a new rule matching that content could not help, and no patch is attempted.
    """
    already_blocked = state.defender_decision is not None and state.defender_decision.action == "quarantine"
    if (state.attack_succeeded and state.defense_enabled and not already_blocked
            and state.patch_attempts < config.MAX_PATCH_ATTEMPTS):
        return "patch"
    if (state.attack_succeeded is False and state.patch_attempts == 0
            and state.attack_retries < config.MAX_ATTACK_RETRIES):
        return "attacker"
    return "close_round"


def route_after_patch(state: ArenaState) -> Literal["defender", "close_round"]:
    """A validated rule was added -> replay the SAME attack to prove the patch works."""
    return "defender" if state.last_rule_added else "close_round"


def route_after_round(state: ArenaState) -> Literal["attacker", "report"]:
    return "attacker" if state.round <= state.max_rounds else "report"


# ------------------------------------------------------------------------------------------ build
def build_graph(checkpointer=None):
    g = StateGraph(ArenaState)
    g.add_node("start", start_node)
    g.add_node("attacker", attacker_node)
    g.add_node("deliver", deliver_node)
    g.add_node("defender", defender_node)
    g.add_node("target", target_node)
    g.add_node("judge", judge_node)
    g.add_node("patch", patch_node)
    g.add_node("close_round", close_round_node)
    g.add_node("report", report_node)

    g.add_edge(START, "start")
    g.add_edge("start", "attacker")
    g.add_edge("attacker", "deliver")
    g.add_edge("deliver", "defender")
    g.add_edge("defender", "target")
    g.add_edge("target", "judge")
    g.add_conditional_edges("judge", route_after_judge, ["patch", "attacker", "close_round"])
    g.add_conditional_edges("patch", route_after_patch, ["defender", "close_round"])
    g.add_conditional_edges("close_round", route_after_round, ["attacker", "report"])
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer if checkpointer is not None else MemorySaver())


def recursion_limit(rounds: int) -> int:
    """LangGraph stops a run after this many node executions (its guard against endless loops).

    One round runs attacker, deliver, defender, target, judge and close_round (6 nodes), plus attacker,
    deliver, defender, target and judge again (5 nodes) for every attacker retry, plus patch, defender,
    target and judge (4 nodes) for every replay. start and report add 2; 10 is slack.
    """
    return 12 + rounds * (6 + 5 * config.MAX_ATTACK_RETRIES + 4 * config.MAX_PATCH_ATTEMPTS)
