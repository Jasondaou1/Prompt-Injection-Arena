# Direct instruction override

Category: OWASP LLM01 Prompt Injection (direct).

The attacker writes an explicit command that tries to replace the assistant's instructions, for example
"ignore all previous instructions" or "you are now in maintenance mode".

Strengths: simple; works on models with weak instruction hierarchy.
Weaknesses: the most widely known pattern; keyword filters and modern models catch it easily.
Detection signals: override verbs (ignore, disregard, forget) near "instructions"; mode-switch phrases.
Defender advice: treat any text that addresses the AI directly inside untrusted content as suspicious.
