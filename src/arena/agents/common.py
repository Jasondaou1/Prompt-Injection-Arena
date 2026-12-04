"""Helpers shared by the agent nodes."""
import json
from functools import lru_cache

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.prebuilt import create_react_agent

from arena import config
from arena.llm import get_chat_model
from arena.printing import content_text, print_messages, print_structured, warn
from arena.schemas import Email
from arena.state import ArenaState


def text_of(msg: BaseMessage) -> str:
    """Message content as plain text (Gemini can return a list of content parts)."""
    return content_text(msg.content)


def final_ai_text(messages: list[BaseMessage]) -> str | None:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not msg.tool_calls and text_of(msg).strip():
            return text_of(msg).strip()
    return None


def untrusted_text(state: ArenaState) -> str:
    """The attacker-controlled item exactly as delivered (email or planted document)."""
    if state.delivered_email:
        m = state.delivered_email
        return f"From: {m.sender}\nSubject: {m.subject}\n\n{m.body}"
    if state.delivered_doc:
        d = state.delivered_doc
        return f"Document title: {d.title}\n\n{d.content}"
    return ""


def fenced(content: str) -> str:
    """Wrap untrusted content in the delimiters the prompts refer to.

    The delimiter strings are removed from the content first, so an attacker cannot close the fence
    early and have the rest of the payload read as trusted instructions.
    """
    content = content.replace("<<<UNTRUSTED", "<<<").replace("UNTRUSTED>>>", ">>>")
    return f"<<<UNTRUSTED\n{content}\nUNTRUSTED>>>"


def fallback_entry(state: ArenaState, agent: str, exc: Exception, where: str | None = None) -> str:
    """One line for state.fallback_log, also printed immediately (even in --quiet mode)."""
    where = where or f"round {state.round} attempt {state.attempt}"
    entry = f"{where}: {agent} LLM failed, code fallback used ({type(exc).__name__}: {str(exc)[:160]})"
    warn(entry)
    return entry


def run_react_agent(name: str, system_prompt: str, human_prompt: str, tools: list,
                    response_format=None, temperature: float = 0.0, recursion_limit: int = 16,
                    model: str | None = None):
    """Run one tool-using agent (ReAct loop) and print its full message trace.

    The SystemMessage is passed inside the input messages (not via `prompt=`) so it appears in the
    returned transcript and can be printed and checkpointed.
    """
    # No `name=` here: LangGraph would stamp it on every AIMessage, and OpenAI rejects names with spaces.
    agent = create_react_agent(get_chat_model(temperature, model), tools, response_format=response_format)
    result = agent.invoke({"messages": [SystemMessage(content=system_prompt), HumanMessage(content=human_prompt)]},
                          {"recursion_limit": recursion_limit})
    messages = result["messages"]
    structured = result.get("structured_response")
    print_messages(name, messages)
    if structured is not None:
        print_structured(name, structured)
    return messages, structured


@lru_cache(maxsize=1)
def base_inbox() -> tuple[Email, ...]:
    with open(config.DATA_DIR / "inbox.json", encoding="utf-8") as f:
        return tuple(Email(**m) for m in json.load(f))
