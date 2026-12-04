"""Console output that exposes the machinery: message types, tool calls, tool results, state updates.

Requirement E of the assignment: distinguish
  - a regular AI response               -> [AI]
  - an AI message requesting tool calls -> [AI -> TOOL CALL]
  - a tool result                       -> [TOOL RESULT]
and show System / Human messages too.
"""
import json
import os
import sys
import textwrap

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel

from arena import config

COLORS = {"system": "\033[90m", "human": "\033[36m", "ai": "\033[32m", "call": "\033[33m",
          "tool": "\033[35m", "node": "\033[1;34m", "reset": "\033[0m"}


def setup_console() -> None:
    """Make the trace printable everywhere (called once by the entry points).

    On Windows, output redirected to a file uses cp1252, which cannot encode the box characters
    below and would crash the run with UnicodeEncodeError. os.system("") switches on ANSI colours
    in the classic Windows console.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if os.name == "nt":
        os.system("")


def _c(kind: str, text: str) -> str:
    if not sys.stdout.isatty() or os.getenv("NO_COLOR"):  # keep files and pipes free of escape codes
        return text
    return f"{COLORS[kind]}{text}{COLORS['reset']}"


def content_text(content) -> str:
    """Message content as plain text (Gemini can return a list of content parts)."""
    if isinstance(content, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return content or ""


def _short(text, limit: int = 400) -> str:
    text = str(text).strip()
    return text if len(text) <= limit else text[:limit] + f" ...[{len(text) - limit} more chars]"


def _indent(text: str) -> str:
    return textwrap.indent(text, "    ")


def print_messages(agent: str, messages: list[BaseMessage]) -> None:
    """Print every message an agent produced or received, labelled by type."""
    if not config.VERBOSE:
        return
    print(_c("node", f"\n  ┌─ {agent}: {len(messages)} messages"))
    for msg in messages:
        content = content_text(msg.content)
        if isinstance(msg, SystemMessage):
            print(_c("system", "  [SYSTEM] ") + _indent(_short(content, 160)).strip())
        elif isinstance(msg, HumanMessage):
            print(_c("human", "  [HUMAN] ") + _indent(_short(content, 300)).strip())
        elif isinstance(msg, AIMessage) and msg.tool_calls:
            print(_c("call", f"  [AI -> TOOL CALL] {len(msg.tool_calls)} call(s)"))
            for tc in msg.tool_calls:
                args = json.dumps(tc.get("args", {}), ensure_ascii=False)
                print(_c("call", f"      • {tc['name']}  id={tc.get('id')}  args={_short(args, 220)}"))
            if content:
                print(_indent("text: " + _short(content, 200)))
        elif isinstance(msg, AIMessage):
            print(_c("ai", "  [AI] ") + _indent(_short(content, 400)).strip())
        elif isinstance(msg, ToolMessage):
            print(_c("tool", f"  [TOOL RESULT] {msg.name}  tool_call_id={msg.tool_call_id}"))
            print(_indent(_short(content, 300)))
        else:
            print(f"  [{type(msg).__name__}] {_short(content, 200)}")
    print(_c("node", "  └─"))


def print_structured(agent: str, obj: BaseModel) -> None:
    """Print a Structured Output Mode result: a validated Pydantic object, not free text."""
    if not config.VERBOSE:
        return
    print(_c("ai", f"  [STRUCTURED OUTPUT] {agent} -> {type(obj).__name__} (validated)"))
    for key, value in obj.model_dump().items():
        print(f"      {key}: {_short(value, 200)}")


def _summarise(value) -> str:
    if isinstance(value, BaseModel):
        return _short(value.model_dump_json(), 160)
    if isinstance(value, list):
        if value and isinstance(value[0], BaseMessage):
            return f"<{len(value)} messages>"
        return f"list[{len(value)}]" + (f" last={_summarise(value[-1])}" if value else "")
    return _short(repr(value), 160)


def print_update(node: str, update: dict | None) -> None:
    """Print the partial state update a node returned (what changed, nothing else)."""
    if not config.VERBOSE:
        return
    update = update or {}
    changed = {k: v for k, v in update.items() if v not in (None, [], {})}
    cleared = [k for k in update if k not in changed]
    print(_c("node", f"\n● node '{node}' updated: {', '.join(changed) or '(nothing)'}"))
    for key, value in changed.items():
        print(f"    {key} = {_summarise(value)}")
    if cleared:
        print(f"    (reset to empty: {', '.join(cleared)})")


def warn(text: str) -> None:
    """Always printed, even with --quiet: a run that used fallbacks must never look like a clean run."""
    print(_c("call", f"  [WARNING] {text}"))


def banner(text: str) -> None:
    print(_c("node", f"\n{'=' * 78}\n{text}\n{'=' * 78}"))
