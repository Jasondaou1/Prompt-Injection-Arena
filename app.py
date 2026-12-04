"""Minimal Streamlit front end for the arena.

    streamlit run app.py

It contains NO agent, tool, prompt, RAG or graph logic: it calls the same `build_graph()` the CLI uses
and only displays what the graph returns (partial state updates, message transcripts, structured
outputs, checkpoints). The CLI (`python -m arena.main`) keeps working without Streamlit.
"""
import json

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel

from arena import config, rag
from arena.graph import build_graph, recursion_limit
from arena.llm import explain_llm_error, preflight
from arena.metrics import history_markdown
from arena.printing import content_text

config.VERBOSE = False  # the terminal trace is not needed here; everything is shown in the page

CONDITIONAL_NODES = {"judge": "route_after_judge", "patch": "route_after_patch", "close_round": "route_after_round"}
RAG_TOOLS = {"search_company_docs", "search_attack_playbook"}
TRANSCRIPTS = {"attacker_transcript", "defender_transcript", "target_transcript"}
STRUCTURED = {"attack": "AttackPlan", "defender_decision": "DefenderDecision", "verdict": "RoundVerdict"}

st.set_page_config(page_title="Prompt-Injection Arena", layout="wide")
st.title("Red vs Blue: prompt-injection arena")
st.caption(f"Provider: `{config.PROVIDER}` · model: `{config.CHAT_MODEL}` · LangGraph + MemorySaver")


# ------------------------------------------------------------------ display helpers (no logic)
def show_messages(messages) -> None:
    """One block per message, labelled by its LangChain type, as in printing.print_messages."""
    for msg in messages:
        text = content_text(msg.content)
        if isinstance(msg, SystemMessage):
            with st.expander("SystemMessage", expanded=False):
                st.text(text)
        elif isinstance(msg, HumanMessage):
            st.markdown("**HumanMessage**")
            st.text(text[:3000])
        elif isinstance(msg, AIMessage) and msg.tool_calls:
            st.markdown(f"**AIMessage → tool call** ({len(msg.tool_calls)})")
            for tc in msg.tool_calls:
                st.code(f"{tc['name']}  id={tc.get('id')}\nargs={json.dumps(tc.get('args', {}), ensure_ascii=False, indent=2)}",
                        language="text")
        elif isinstance(msg, AIMessage):
            st.markdown("**AIMessage** (regular response)")
            st.write(text or "(empty)")
        elif isinstance(msg, ToolMessage):
            label = "ToolMessage (RAG retrieval)" if msg.name in RAG_TOOLS else "ToolMessage (tool result)"
            st.markdown(f"**{label}** `{msg.name}`  tool_call_id=`{msg.tool_call_id}`")
            st.text(text[:3000])


def show_update(node: str, update: dict, next_node: str | None) -> None:
    changed = {k: v for k, v in (update or {}).items() if v not in (None, [], {})}
    with st.expander(f"● {node}  →  updated: {', '.join(changed) or '(nothing)'}", expanded=False):
        if node in CONDITIONAL_NODES and next_node:
            st.info(f"Conditional edge `{CONDITIONAL_NODES[node]}` chose: **{next_node}**")
        for key, value in changed.items():
            if key in TRANSCRIPTS:
                st.markdown(f"##### `{key}`: {len(value)} messages")
                show_messages(value)
            elif isinstance(value, BaseModel):
                title = STRUCTURED.get(key, type(value).__name__)
                st.markdown(f"##### `{key}`: structured output `{title}` (validated Pydantic)")
                st.json(value.model_dump())
            elif isinstance(value, list) and value and isinstance(value[-1], BaseModel):
                st.markdown(f"##### `{key}`: list of {len(value)}, latest:")
                st.json(value[-1].model_dump())
            else:
                st.markdown(f"##### `{key}`")
                st.write(value)


# ------------------------------------------------------------------ session: one graph = one MemorySaver
if "graph" not in st.session_state:
    st.session_state.graph = build_graph()
    st.session_state.runs = 0
graph = st.session_state.graph

with st.sidebar:
    st.header("Run settings")
    thread_id = st.text_input("Thread id (same id = resume from checkpoint)", value="streamlit-demo")
    rounds = st.number_input("Rounds", min_value=1, max_value=10, value=1)
    defense = st.checkbox("Defender enabled", value=True)
    st.caption("A thread that already has history continues at the next round and keeps its learned rules.")

user_task = st.text_area("Task for the email assistant (the user's request)", value=config.DEFAULT_USER_TASK, height=90)
run = st.button("Run the arena", type="primary")

if run:
    try:
        preflight()
        if not rag.is_built():
            with st.spinner("Building the vector database (first run only)..."):
                st.write(rag.build_vector_db())
    except SystemExit as exc:  # preflight / config errors are already plain-language
        st.error(str(exc))
        st.stop()
    except Exception as exc:  # noqa: BLE001 - e.g. embeddings call failing while building the DB
        st.error(f"{explain_llm_error(exc)}\n\nDetails: {type(exc).__name__}: {exc}")
        st.stop()

    cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_limit(int(rounds))}
    inputs = {"rounds_requested": int(rounds), "defense_enabled": defense, "user_task": user_task}
    steps: list[tuple[str, dict]] = []
    st.subheader("Execution")
    progress = st.status("Running the LangGraph workflow...", expanded=True)
    try:
        for chunk in graph.stream(inputs, cfg, stream_mode="updates"):
            for node, update in chunk.items():
                steps.append((node, update or {}))
                progress.write(f"● {node}")
    except Exception as exc:  # noqa: BLE001
        progress.update(label="Run failed", state="error")
        st.error(f"{explain_llm_error(exc)}\n\nDetails: {type(exc).__name__}: {exc}")
        st.stop()
    progress.update(label=f"Done: {len(steps)} node executions", state="complete", expanded=False)
    st.session_state.runs += 1
    st.session_state.last = (thread_id, steps)

if "last" in st.session_state:
    thread_id, steps = st.session_state.last
    values = graph.get_state({"configurable": {"thread_id": thread_id}}).values

    tab_result, tab_trace, tab_state = st.tabs(["Result", "Agent trace", "State and checkpoints"])

    with tab_result:
        fallbacks = values.get("fallback_log", [])
        if fallbacks:
            st.warning(f"{len(fallbacks)} LLM call(s) failed and were replaced by code fallbacks; "
                       "these results do not fully reflect the model.\n\n" + "\n".join(f"- {f}" for f in fallbacks))
        st.markdown("#### Metrics (computed by code)")
        st.json(values.get("metrics", {}))
        st.markdown("#### Round history")
        st.markdown(history_markdown(values.get("history", [])))
        st.markdown("#### Learned rules")
        for r in values.get("rulebook", []):
            st.code(f"{r.name}: /{r.pattern}/  - {r.rationale}", language="text")
        st.markdown("#### Reporter's final report")
        st.markdown(values.get("final_report") or "(no report)")

    with tab_trace:
        st.markdown("**Execution sequence:** " + " → ".join(n for n, _ in steps))
        for i, (node, update) in enumerate(steps):
            nxt = steps[i + 1][0] if i + 1 < len(steps) else "END"
            show_update(node, update, nxt)

    with tab_state:
        st.markdown(f"Checkpoints saved by `MemorySaver` for thread `{thread_id}` (newest first):")
        rows = []
        for snap in graph.get_state_history({"configurable": {"thread_id": thread_id}}):
            v = snap.values
            rows.append({"step": snap.metadata.get("step"), "next": ", ".join(snap.next) or "END",
                         "round": v.get("round"), "attempt": v.get("attempt"),
                         "rules": len(v.get("rulebook", [])), "history": len(v.get("history", []))})
        st.dataframe(rows, width="stretch")
        with st.expander("Graph structure (Mermaid)"):
            st.code(graph.get_graph().draw_mermaid(), language="text")
