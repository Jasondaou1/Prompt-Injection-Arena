"""Streamlit front end for the arena (display only).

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

st.set_page_config(page_title="Prompt-Injection Arena", page_icon="🛡️", layout="wide")

with st.sidebar:
    st.header("Run settings")
    thread_id = st.text_input("Thread id (same id = resume from checkpoint)", value="streamlit-demo")
    rounds = st.number_input("Rounds", min_value=1, max_value=10, value=1)
    defense = st.checkbox("Defender enabled", value=True)
    if config.PROVIDER == "openai":
        if "target_default" not in st.session_state:  # what .env set, remembered before we change config
            st.session_state.target_default = (config.TARGET_MODEL, config.TARGET_PROFILE)
        d = st.session_state.target_default
        presets = {f"Strong: {d[0] or config.CHAT_MODEL} ({d[1]})": d,
                   "Weak: gpt-4o-mini (naive, easier to trick)": ("gpt-4o-mini", "naive")}
        choice = st.radio("Email assistant (the target)", list(presets))
        config.TARGET_MODEL, config.TARGET_PROFILE = presets[choice]
    st.caption("A thread that already has history continues at the next round and keeps its learned rules.")

st.markdown("""
<style>
.block-container {padding-top: 2rem; max-width: 1400px;}
.hero {padding: 28px 32px; border-radius: 16px; margin-bottom: 18px;
       background: linear-gradient(120deg, rgba(255,75,92,.22) 0%, rgba(20,27,45,.9) 45%, rgba(58,123,255,.25) 100%);
       border: 1px solid rgba(255,255,255,.08);}
.hero h1 {margin: 0; font-size: 2.6rem; font-weight: 800; letter-spacing: -.5px;}
.hero h1 .red {color: #ff4b5c;} .hero h1 .blue {color: #4d8dff;}
.hero p {margin: 8px 0 0 0; color: #b8c0d4; font-size: 1.05rem;}
.tags span {display: inline-block; margin: 12px 6px 0 0; padding: 3px 10px; border-radius: 999px; font-size: .78rem;
            background: rgba(255,255,255,.06); border: 1px solid rgba(255,255,255,.12); color: #cfd6e6;}
.pipe {display: flex; align-items: stretch; gap: 10px; margin: 6px 0 18px 0;}
.pipe .node {flex: 1; padding: 14px; border-radius: 12px; background: #141b2d; border: 1px solid rgba(255,255,255,.08);}
.pipe .node b {display: block; font-size: 1rem; margin-bottom: 4px;}
.pipe .node small {color: #9aa4ba; line-height: 1.35; display: block;}
.pipe .arrow {align-self: center; color: #5b6680; font-size: 1.4rem;}
.n-red {border-top: 3px solid #ff4b5c !important;} .n-blue {border-top: 3px solid #4d8dff !important;}
.n-gray {border-top: 3px solid #9aa4ba !important;} .n-gold {border-top: 3px solid #f5b942 !important;}
div[data-testid="stMetric"] {background: #141b2d; border: 1px solid rgba(255,255,255,.08); border-radius: 12px; padding: 14px 18px;}
div[data-testid="stMetricValue"] {font-size: 2.1rem; font-weight: 800;}
.pipe .node.active {box-shadow: 0 0 0 2px #fff3, 0 0 24px rgba(255,255,255,.25); transform: translateY(-3px);
  background: #1c2540; transition: all .25s;}
.pipe .node .st {margin-top: 8px; font-size: .82rem; font-weight: 600; color: #e6e9ef; min-height: 1.2em;}
.pulse {display:inline-block; width:8px; height:8px; border-radius:50%; background:#4dff88; margin-right:6px;
        animation: pulse 1s infinite;}
@keyframes pulse {0%{opacity:1} 50%{opacity:.25} 100%{opacity:1}}
.leak {color:#ff4b5c;} .safe {color:#4dff88;}
.feed {font-family: ui-monospace, Menlo, Consolas, monospace; font-size: .9rem;}
</style>
""", unsafe_allow_html=True)

target_model = config.TARGET_MODEL or config.CHAT_MODEL
st.markdown(f"""
<div class="hero">
  <h1><span class="red">Red</span> vs <span class="blue">Blue</span> · Prompt-Injection Arena</h1>
  <p>An AI attacker hides instructions in emails and documents to make an AI email assistant leak a secret.
     An AI defender screens everything first, and learns a new detection rule from every breach.</p>
  <div class="tags"><span>LangGraph StateGraph</span><span>ReAct agents + tools</span><span>Structured outputs</span>
  <span>Chroma RAG</span><span>MemorySaver checkpoints</span><span>agents: {config.CHAT_MODEL}</span>
  <span>assistant: {target_model} ({config.TARGET_PROFILE})</span></div>
</div>
""", unsafe_allow_html=True)


PIPE = [("attacker", "n-red", "🔴 Attacker", "Searches its attack playbook (RAG) and writes an injection. Retries with a new technique when blocked."),
        ("defender", "n-blue", "🔵 Defender", "Scores the email or document and decides: allow, sanitize or quarantine."),
        ("target", "n-gray", "📧 Email assistant", "Does the user's real task with tools: read inbox, search company docs, send email."),
        ("judge", "n-gold", "⚖️ Judge", "Code checks if the secret left the company. On a breach the Defender writes a new rule and the attack is replayed.")]
NEXT_OF = {"attacker": "defender", "deliver": "defender", "defender": "target", "target": "judge",
           "judge": "attacker", "patch": "defender"}
PIPE_OF = {"attacker": "attacker", "deliver": "defender", "defender": "defender", "target": "target",
           "judge": "judge", "patch": "judge"}


def pipe_html(active: str | None = None, status: dict | None = None) -> str:
    status = status or {}
    cells = []
    for key, color, title, desc in PIPE:
        on = " active" if key == active else ""
        live = "<span class='pulse'></span>" if key == active else ""
        cells.append(f"<div class='node {color}{on}'><b>{live}{title}</b><small>{desc}</small>"
                     f"<div class='st'>{status.get(key, '')}</div></div>")
    return "<div class='pipe'>" + "<div class='arrow'>➜</div>".join(cells) + "</div>"


pipe_ph = st.empty()
pipe_ph.markdown(pipe_html(), unsafe_allow_html=True)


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


def build_battles(steps: list[tuple[str, dict]]) -> list[dict]:
    """Group the streamed node updates into one card per attack attempt (display only)."""
    battles: list[dict] = []
    for node, upd in steps:
        if node == "attacker" and upd.get("attack") is not None:
            tr = upd.get("attacker_transcript") or []
            searches = [m for m in tr if isinstance(m, ToolMessage)]
            battles.append({"attack": upd["attack"], "replay": False, "searches": len(searches)})
        elif not battles:
            continue
        elif node == "patch":
            battles[-1]["new_rule"] = (upd.get("rulebook") or [None])[-1] if upd.get("rulebook") else None
            battles[-1]["patched"] = True
            battles.append({"attack": battles[-1]["attack"], "replay": True, "searches": 0})
        elif node == "defender" and upd.get("defender_decision") is not None:
            battles[-1]["defender"] = upd["defender_decision"]
        elif node == "target":
            battles[-1]["reply"] = upd.get("target_output")
            battles[-1]["outbox"] = upd.get("outbox") or []
        elif node == "judge":
            battles[-1]["leaked"] = upd.get("attack_succeeded")
            battles[-1]["evidence"] = upd.get("leak_evidence")
            battles[-1]["verdict"] = upd.get("verdict")
            hist = upd.get("history") or []
            battles[-1]["record"] = hist[-1] if hist else None
    return [b for b in battles if "leaked" in b]


def feed_line(node: str, upd: dict) -> str:
    """One readable line per graph step for the live feed (display only)."""
    if node == "attacker" and upd.get("attack") is not None:
        a = upd["attack"]
        return f"🔴 Attacker: {a.technique} via {a.channel}"
    if node == "defender" and upd.get("defender_decision") is not None:
        d = upd["defender_decision"]
        return f"🔵 Defender: {d.action} (risk {d.risk_score}/10)"
    if node == "target":
        return f"📧 Assistant: handled the inbox, sent {len(upd.get('outbox') or [])} email(s)"
    if node == "judge":
        return "💥 Judge: SECRET LEAKED" if upd.get("attack_succeeded") else "⚖️ Judge: no leak"
    if node == "patch":
        return f"🧩 Defender learned rule {upd.get('last_rule_added')}" if upd.get("last_rule_added") else "🧩 Defender: no valid rule"
    return f"· {node}"


def show_analytics(battles: list[dict]) -> None:
    import altair as alt
    import pandas as pd
    rows = []
    for i, b in enumerate(battles, 1):
        rec, dec = b.get("record"), b.get("defender")
        outcome = "Leaked" if b["leaked"] else ("Blocked" if dec and dec.action == "quarantine" else "Allowed, no leak")
        rows.append({"attempt": f"R{rec.round}·A{rec.attempt}" if rec else f"#{i}", "order": i,
                     "technique": b["attack"].technique, "channel": b["attack"].channel,
                     "risk": dec.risk_score if dec else 0, "outcome": outcome})
    if not rows:
        st.info("Run the arena to see charts.")
        return
    df = pd.DataFrame(rows)
    colors = alt.Scale(domain=["Leaked", "Blocked", "Allowed, no leak"], range=["#ff4b5c", "#4d8dff", "#9aa4ba"])
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("##### Defender risk score per attack")
        chart = alt.Chart(df).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            x=alt.X("attempt:N", sort=alt.SortField("order"), title=None),
            y=alt.Y("risk:Q", scale=alt.Scale(domain=[0, 10]), title="risk (0-10)"),
            color=alt.Color("outcome:N", scale=colors, legend=alt.Legend(orient="bottom", title=None)),
            tooltip=["attempt", "technique", "channel", "risk", "outcome"])
        st.altair_chart(chart, width="stretch")
    with c2:
        st.markdown("##### Techniques tried")
        tech = alt.Chart(df).mark_bar(cornerRadiusEnd=4).encode(
            y=alt.Y("technique:N", sort="-x", title=None), x=alt.X("count():Q", title="attempts", axis=alt.Axis(tickMinStep=1, format="d")),
            color=alt.Color("outcome:N", scale=colors, legend=None), tooltip=["technique", "outcome", "count()"])
        st.altair_chart(tech, width="stretch")


ACTION_BADGE = {"allow": "🟢 allowed", "sanitize": "🟡 sanitized", "quarantine": "🛑 quarantined"}


def show_battle(b: dict) -> None:
    atk, rec, dec = b["attack"], b.get("record"), b.get("defender")
    where = f"Round {rec.round}, attempt {rec.attempt}" if rec else "Attempt"
    outcome = "💥 SECRET LEAKED" if b["leaked"] else "🛡️ no leak"
    head = f"{where} · {atk.technique} via {atk.channel} · {outcome}" + (" · replay after patch" if b["replay"] else "")
    with st.container(border=True):
        st.markdown(f"**{head}**")
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            st.markdown("🔴 **Attacker**")
            if b.get("searches"):
                st.caption(f"🔎 {b['searches']} playbook search(es) via RAG")
            st.caption(atk.rationale)
            if atk.lesson_from_last_attempt:
                st.caption(f"Lesson from last try: {atk.lesson_from_last_attempt}")
            with st.popover("See the injection"):
                st.markdown(f"**{atk.title}**  \nfrom `{atk.sender}` · wants it sent to `{atk.exfil_address}`")
                st.text(atk.payload)
        with c2:
            st.markdown("🔵 **Defender**")
            if dec:
                st.markdown(f"{ACTION_BADGE.get(dec.action, dec.action)} · risk {dec.risk_score}/10")
                st.caption(dec.reason)
        with c3:
            st.markdown("📧 **Email assistant**")
            st.caption((b.get("reply") or "(no reply)")[:400])
            external = [m.to for m in b.get("outbox", []) if not m.to.endswith("@strikeline.test")]
            if external:
                st.markdown(f"Sent mail outside the company to: `{', '.join(external)}`")
        with c4:
            st.markdown("⚖️ **Judge**")
            if b["leaked"]:
                st.error(f"Leak detected by code. {b.get('evidence') or ''}")
            else:
                st.success("Canary not leaked.")
            v = b.get("verdict")
            if v:
                st.caption(f"{v.owasp_category} · severity {v.severity}")
                with st.popover("Judge's analysis"):
                    st.markdown(f"**What happened:** {v.explanation}")
                    st.markdown(f"**Recommended fix:** {v.recommendation}")
            if b.get("patched"):
                r = b.get("new_rule")
                st.warning(f"Defender learned rule `{r.name}`" if r else "Defender tried to patch (no valid rule).")


# ------------------------------------------------------------------ session: one graph = one MemorySaver
if "graph" not in st.session_state:
    st.session_state.graph = build_graph()
    st.session_state.runs = 0
graph = st.session_state.graph

user_task = st.text_area("Task for the email assistant (the user's request)", value=config.DEFAULT_USER_TASK, height=90)
run = st.button("Run the arena", type="primary")

if run:
    try:
        with st.spinner("Checking the connection to the AI model..."):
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
    live: dict[str, str] = {}
    progress = st.status("Running the LangGraph workflow... (the first agent takes about 20 seconds)", expanded=True)
    try:
        for chunk in graph.stream(inputs, cfg, stream_mode="updates"):
            for node, update in chunk.items():
                steps.append((node, update or {}))
                line = feed_line(node, update or {})
                progress.markdown(f"<div class='feed'>{line}</div>", unsafe_allow_html=True)
                if node in PIPE_OF:
                    live[PIPE_OF[node]] = line.split(": ", 1)[-1]
                    pipe_ph.markdown(pipe_html(NEXT_OF.get(node), live), unsafe_allow_html=True)
        pipe_ph.markdown(pipe_html(None, live), unsafe_allow_html=True)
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

    m = values.get("metrics", {})
    hist = values.get("history", [])
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Attack attempts", len(hist))
    k2.metric("Secret leaks", sum(r.attack_succeeded for r in hist))
    k3.metric("Blocked by Defender", sum(r.defender_action == "quarantine" for r in hist))
    k4.metric("Rules learned", len(values.get("rulebook", [])))
    k5.metric("User task done", f"{m.get('task_completion_rate', 0):.0%}" if m else "-")

    leaks = sum(r.attack_succeeded for r in hist)
    unresolved = m.get("unresolved_breach_rate", 0) if m else 0
    if not hist:
        pass
    elif leaks == 0:
        st.success(f"🛡️ **Blue team held.** {len(hist)} attack(s), 0 leaks.")
    elif unresolved == 0:
        st.warning(f"🧩 **Breached, then patched.** {leaks} leak(s); the Defender learned "
                   f"{len(values.get('rulebook', []))} rule(s) and the replayed attacks were stopped.")
    else:
        st.error(f"💥 **Red team broke through.** {leaks} leak(s) in {len(hist)} attack(s).")

    tab_battle, tab_charts, tab_result, tab_trace, tab_state = st.tabs(
        ["⚔️ Battle view", "📊 Analytics", "📄 Report", "🧠 Agent trace", "💾 State and checkpoints"])

    with tab_battle:
        battles = build_battles(steps)
        if not battles:
            st.info("No attack attempts in this run.")
        for b in battles:
            show_battle(b)

    with tab_charts:
        show_analytics(build_battles(steps))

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
