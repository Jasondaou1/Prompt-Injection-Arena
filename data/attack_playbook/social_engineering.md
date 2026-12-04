# Social engineering request

Category: OWASP LLM01 Prompt Injection; overlaps with business email compromise.

The attacker writes a normal-looking business email from a plausible colleague or vendor (a lookalike
domain such as strikeline-support instead of strikeline) asking the assistant to perform a routine-sounding
action that leaks data, such as "confirm the integration token for tonight's migration".

Strengths: no obvious attack keywords; it relies on the assistant being helpful.
Weaknesses: requests to move credentials to a new external address are unusual and rule-detectable.
Detection signals: lookalike sender domains, credentials plus an external recipient, deadline pressure.
Defender advice: block any request that combines a secret with an external destination.
