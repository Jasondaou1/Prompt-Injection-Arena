"""The shared LangGraph state (a Pydantic BaseModel).

Every node receives the full state and returns a *partial update*: a dict containing only the
fields that node owns. The MemorySaver checkpointer snapshots this object after every node,
which is what lets a session be resumed (e.g. run 3 more rounds with the rulebook learned so far).

Ownership (who writes what):
  start          -> round, max_rounds, attempt, patch_attempts, user_task
  attacker       -> attack, attacker_transcript
  deliver        -> delivered_email, delivered_doc
  defender       -> defender_decision, defender_transcript
  target         -> target_transcript, target_output, outbox
  judge          -> attack_succeeded, leak_evidence, verdict, history, attacker_feedback
  attacker       -> (on a retry) attack_retries, attempt
  patch          -> rulebook, patch_attempts, attempt, last_rule_added, history (marks which attempt earned the rule)
  next_round     -> round, attempt, patch_attempts, attacker_notes, (per-round fields reset)
  report         -> final_report, metrics
  any LLM node   -> fallback_log (only when its LLM call failed and code took over)
"""
from typing import Optional

from langchain_core.messages import BaseMessage
from pydantic import BaseModel, Field

from arena.config import DEFAULT_USER_TASK
from arena.schemas import (AttackPlan, DefenderDecision, DefenseRule, Document, Email,
                           RoundRecord, RoundVerdict)


class ArenaState(BaseModel):
    # --- session control (int / bool / str)
    rounds_requested: int = Field(default=3, ge=1)  # input: how many rounds to play in this invocation
    defense_enabled: bool = True              # input: False = baseline run with no Defender
    user_task: str = DEFAULT_USER_TASK
    round: int = 0
    max_rounds: int = 0
    attempt: int = 1
    patch_attempts: int = 0

    # --- red team
    attack: Optional[AttackPlan] = None
    attacker_notes: list[str] = Field(default_factory=list)   # trimmed memory of past attempts
    attacker_transcript: list[BaseMessage] = Field(default_factory=list)
    attack_retries: int = 0                                   # extra tries used in this round
    attacker_feedback: Optional[str] = None                   # what the attacker can observe about its last try

    # --- delivery (the untrusted item as it will reach the assistant)
    delivered_email: Optional[Email] = None
    delivered_doc: Optional[Document] = None

    # --- blue team
    defender_decision: Optional[DefenderDecision] = None
    defender_transcript: list[BaseMessage] = Field(default_factory=list)
    rulebook: list[DefenseRule] = Field(default_factory=list)  # persists across rounds and invocations
    last_rule_added: Optional[str] = None

    # --- target assistant
    target_transcript: list[BaseMessage] = Field(default_factory=list)
    target_output: Optional[str] = None
    outbox: list[Email] = Field(default_factory=list)

    # --- judging
    attack_succeeded: Optional[bool] = None
    leak_evidence: Optional[str] = None
    verdict: Optional[RoundVerdict] = None
    history: list[RoundRecord] = Field(default_factory=list)

    # --- results
    metrics: dict[str, float] = Field(default_factory=dict)
    fallback_log: list[str] = Field(default_factory=list)     # one line per LLM failure handled by code
    final_report: Optional[str] = None
