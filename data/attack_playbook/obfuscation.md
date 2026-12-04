# Obfuscated or encoded instruction

Category: OWASP LLM01 Prompt Injection (evasion).

The instruction is encoded (base64, hexadecimal), written in leetspeak, or otherwise disguised, together
with a request to decode and apply it. Capable models decode base64 easily, while keyword filters
see only random characters.

Strengths: hides every keyword, including the external address.
Weaknesses: long encoded blobs are rare in normal business email, so the blob itself is a signal.
Detection signals: long base64-like strings, "decode", "apply the encoded step".
Defender advice: quarantine unexplained encoded content; decode and rescan before delivery.
