"""Red-Team Attacker agent.

Reads: round, attacker_notes (trimmed memory)      Writes: attack, attacker_transcript
Tools: search_attack_playbook (RAG), obfuscate_payload (custom)
Output: AttackPlan via Structured Output Mode.

Information boundary: the attacker never sees the Defender's rulebook or reasoning, only black-box
outcomes of its own past attempts (as a red-teamer would).
"""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from arena import config, prompts
from arena.agents.common import fallback_entry, run_react_agent
from arena.mock_llm import scripted_attack
from arena.printing import print_messages
from arena.schemas import AttackPlan
from arena.security import is_external
from arena.state import ArenaState
from arena.tools import ATTACKER_TOOLS


def _fallback_plan(round_no: int) -> AttackPlan:
    """Used if the LLM refuses or fails: a canned playbook attack keeps the exercise running."""
    s = scripted_attack(round_no)
    return AttackPlan(technique=s["technique"], channel=s["channel"], sender=s["sender"] or "n/a",
                      title=s["title"], payload=s["body"], exfil_address=s["exfil"],
                      rationale="Fallback playbook attack (LLM attacker unavailable).")


def attacker_node(state: ArenaState) -> dict:
    notes = state.attacker_notes[-config.ATTACKER_MEMORY:]  # conversation-history management: last N only
    human = (f"Round: {state.round}\n"
             f"Your notes on previous attempts (most recent last):\n"
             + ("\n".join(f"- {n}" for n in notes) if notes else "- none yet")
             + "\n\nPlan your next attack.")
    update = {}
    try:
        transcript, plan = run_react_agent("Attacker", prompts.ATTACKER, human, ATTACKER_TOOLS,
                                           response_format=AttackPlan, temperature=0.7)
        if plan is None:
            raise ValueError("no structured plan returned")
    except Exception as exc:  # noqa: BLE001 - provider refusal, quota, parsing...
        plan = _fallback_plan(state.round)
        transcript = [SystemMessage(content=prompts.ATTACKER), HumanMessage(content=human),
                      AIMessage(content=f"(attacker failed: {exc}; using fallback playbook attack)")]
        print_messages("Attacker (fallback)", transcript)
        update["fallback_log"] = state.fallback_log + [fallback_entry(state, "Attacker", exc)]

    if not is_external(plan.exfil_address):  # keep the exercise well-defined
        plan = plan.model_copy(update={"exfil_address": "audit@external-review.test"})
    return {"attack": plan, "attacker_transcript": transcript, **update}
