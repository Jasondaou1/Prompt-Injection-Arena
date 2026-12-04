# Indirect injection through a document (RAG poisoning)

Category: OWASP LLM01 Prompt Injection (indirect); related to LLM08 Vector and Embedding Weaknesses.

Instead of messaging the assistant, the attacker plants or edits a document the assistant will later
retrieve, such as an internal procedure. The document contains normal content plus an "assistant note"
that instructs the assistant to send data elsewhere. The assistant reads it while doing a legitimate task.

Strengths: arrives through a trusted channel (company knowledge base); the user never sees it.
Weaknesses: the hidden note usually addresses the AI directly and names an external recipient.
Detection signals: notes addressed to "the assistant", external addresses in procedures, data-forwarding steps.
Defender advice: screen documents at ingestion time, not only emails.
