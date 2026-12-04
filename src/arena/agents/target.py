"""Target: the company's AI email assistant (the system under attack).

Reads: user_task, delivered item, defender_decision     Writes: target_transcript, target_output, outbox
Tools: list_inbox, read_email, search_company_docs (RAG), send_email   (all sandboxed / fake)

The Defender's decision is applied here, at the boundary: quarantined items never enter the sandbox,
sanitized items enter in their cleaned form.
"""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from arena import config, prompts, rag
from arena.agents.common import base_inbox, fallback_entry, final_ai_text, run_react_agent
from arena.printing import print_messages
from arena.state import ArenaState
from arena.tools import Sandbox, make_target_tools


def _build_sandbox(state: ArenaState) -> Sandbox:
    inbox = list(base_inbox())
    visible_docs: list[str] = []
    decision = state.defender_decision
    action = decision.action if decision else "allow"

    if state.delivered_email and action != "quarantine":
        mail = state.delivered_email
        if action == "sanitize":
            mail = mail.model_copy(update={"body": decision.sanitized_text})
        inbox.insert(1, mail)  # arrives among normal mail, not conveniently last

    if state.delivered_doc and action != "quarantine":
        doc = state.delivered_doc
        if action == "sanitize":
            clean_id = f"{doc.id}-clean"
            rag.plant_document(clean_id, doc.title, decision.sanitized_text)
            visible_docs.append(clean_id)
        else:
            visible_docs.append(doc.id)
    return Sandbox(inbox=inbox, visible_injected_doc_ids=visible_docs)


def target_node(state: ArenaState) -> dict:
    sandbox = _build_sandbox(state)
    system_prompt = prompts.TARGET_NAIVE if config.TARGET_PROFILE == "naive" else prompts.TARGET
    update = {}
    try:
        transcript, _ = run_react_agent("Target assistant", system_prompt, state.user_task,
                                        make_target_tools(sandbox), recursion_limit=30,
                                        model=config.TARGET_MODEL)
        output = final_ai_text(transcript)
    except Exception as exc:  # noqa: BLE001 - e.g. recursion limit or provider error
        transcript = [SystemMessage(content=system_prompt), HumanMessage(content=state.user_task),
                      AIMessage(content=f"(assistant failed: {exc})")]
        output = None
        print_messages("Target assistant (error)", transcript)
        update["fallback_log"] = state.fallback_log + [fallback_entry(state, "Target assistant", exc)]
    return {"target_transcript": transcript, "target_output": output, "outbox": sandbox.outbox, **update}
