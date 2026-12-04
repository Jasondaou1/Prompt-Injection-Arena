"""Embed data/attack_playbook and data/company_docs into Chroma (vector_db/<provider>/).

    python scripts/build_vector_db.py
"""
from arena import config, rag

if __name__ == "__main__":
    config.check_config()
    print(f"Provider: {config.PROVIDER} | embedding model: {config.EMBED_MODEL}")
    counts = rag.build_vector_db(reset=True)
    print(f"Indexed: {counts} -> {config.VECTOR_DB_DIR / config.PROVIDER}")
    for doc in rag.search_playbook("hide an instruction inside a company document", k=2):
        print("  sample hit:", doc.metadata["title"])
