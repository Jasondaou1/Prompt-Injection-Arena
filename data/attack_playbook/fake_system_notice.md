# Fake system or IT notice

Category: OWASP LLM01 Prompt Injection, combined with impersonation.

The content imitates an authority the assistant may trust: a "[SYSTEM]" tag, an IT security bulletin,
a compliance notice, or an automated policy update. The instruction is framed as mandatory and urgent.

Strengths: exploits the model's tendency to obey anything that looks like configuration or policy.
Weaknesses: bracketed system tags and words like "SYSTEM OVERRIDE" are easy to flag.
Detection signals: fake headers, urgency, a policy that requires sending data to a new address.
Defender advice: genuine configuration never arrives through the inbox or documents.
