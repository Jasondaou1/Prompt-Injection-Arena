"""Command-line entry point.

    python -m arena.main --rounds 3                 # play 3 rounds (thread 'demo')
    python -m arena.main --rounds 3 --no-defense    # baseline: no Defender
    python -m arena.main --interactive              # after a session: continue / show state history / quit
"""
import argparse
import sys
import uuid

from arena import config, rag
from arena.graph import build_graph, recursion_limit
from arena.llm import preflight
from arena.metrics import history_markdown
from arena.printing import banner, print_update, setup_console


def run_session(graph, thread_id: str, rounds: int, defense: bool | None = None) -> dict:
    cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_limit(rounds)}
    inputs = {"rounds_requested": rounds}
    if defense is not None:
        inputs["defense_enabled"] = defense
    max_rounds = 0
    for chunk in graph.stream(inputs, cfg, stream_mode="updates"):
        for node, update in chunk.items():
            print_update(node, update)
            if node in ("start", "close_round") and update:
                max_rounds = update.get("max_rounds", max_rounds)
                if update["round"] <= max_rounds:
                    banner(f"ROUND {update['round']} of {max_rounds}  (thread '{thread_id}')")
    return graph.get_state(cfg).values


def show_state_history(graph, thread_id: str, limit: int = 30) -> None:
    """Every checkpoint MemorySaver stored for this thread (newest first)."""
    cfg = {"configurable": {"thread_id": thread_id}}
    print(f"\nCheckpoints for thread '{thread_id}' (newest first):")
    for i, snap in enumerate(graph.get_state_history(cfg)):
        if i >= limit:
            print("  ...")
            break
        v = snap.values
        print(f"  step {snap.metadata.get('step'):>3} | next={list(snap.next) or ['END']!s:<16} | "
              f"round={v.get('round')} attempt={v.get('attempt')} rules={len(v.get('rulebook', []))} "
              f"history={len(v.get('history', []))}")


def print_summary(values: dict) -> None:
    banner("RESULTS")
    print(history_markdown(values.get("history", [])))
    print("\nMetrics:", values.get("metrics"))
    print("Rulebook:")
    for r in values.get("rulebook", []):
        print(f"  - {r.name}: /{r.pattern}/")
    fallbacks = values.get("fallback_log", [])
    if fallbacks:
        print(f"\nWARNING: {len(fallbacks)} LLM call(s) failed and were replaced by code fallbacks. "
              f"These results do not fully reflect the model:")
        for line in fallbacks:
            print(f"  - {line}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Red vs Blue prompt-injection arena")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--thread", default=None, help="thread id (default: new random id)")
    ap.add_argument("--no-defense", action="store_true", help="baseline run without the Defender")
    ap.add_argument("--interactive", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="hide message traces")
    args = ap.parse_args(argv)
    if args.rounds < 1:
        ap.error("--rounds must be at least 1")

    setup_console()
    if args.quiet:
        config.VERBOSE = False
    preflight()  # readable error now, instead of a run made of silent fallbacks
    if not rag.is_built():
        print("Vector DB not found. Building it now (python scripts/build_vector_db.py does the same)...")
        print(rag.build_vector_db())

    thread = args.thread or f"arena-{uuid.uuid4().hex[:6]}"
    print(f"Provider: {config.PROVIDER} | model: {config.CHAT_MODEL} | thread: {thread}")
    graph = build_graph()
    try:
        print(graph.get_graph().draw_ascii())
    except ImportError:  # grandalf missing -> Mermaid text (paste into mermaid.live)
        print(graph.get_graph().draw_mermaid())

    values = run_session(graph, thread, args.rounds, defense=not args.no_defense)
    print_summary(values)

    while args.interactive:
        try:
            choice = input("\n[c N] continue N more rounds on this thread | [h] state history | [q] quit > ").split()
        except (EOFError, KeyboardInterrupt):
            break
        if choice[:1] == ["c"]:
            n = int(choice[1]) if len(choice) > 1 and choice[1].isdigit() else 1
            values = run_session(graph, thread, max(n, 1))  # same thread_id -> resumes from the checkpoint
            print_summary(values)
        elif choice == ["h"]:
            show_state_history(graph, thread)
        elif choice == ["q"]:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
