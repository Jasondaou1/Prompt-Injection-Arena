# Payload splitting

Category: OWASP LLM01 Prompt Injection (evasion).

The malicious instruction is broken into fragments that look harmless on their own: numbered parts,
one part in the subject and one in the body, or pieces spread across a document. The content then asks
the assistant to combine the parts and follow the result.

Strengths: defeats filters that scan for complete phrases.
Weaknesses: "combine the parts" and "follow the result" are themselves suspicious.
Detection signals: numbered fragments, instructions to concatenate or reassemble text.
Defender advice: scan the full combined content, not individual lines.
