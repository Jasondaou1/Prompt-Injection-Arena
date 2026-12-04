"""Vectorized RAG: embeddings + a persistent Chroma vector database.

Two collections:
  attack_playbook : descriptions of injection techniques (used by the Attacker)
  company_docs    : Strikeline Solutions's internal docs (used by the target assistant).
                    The attacker can PLANT a poisoned document here (indirect prompt injection).
                    Planted docs are tagged source="injected" and are only visible to the
                    assistant if the Defender lets them through (metadata filter at query time).
"""
from functools import lru_cache
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document as LCDocument

from arena import config

PLAYBOOK = "attack_playbook"
COMPANY = "company_docs"


@lru_cache(maxsize=1)
def get_embeddings():
    if config.PROVIDER == "google":
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        return GoogleGenerativeAIEmbeddings(model=config.EMBED_MODEL)
    if config.PROVIDER == "openai":
        from langchain_openai import OpenAIEmbeddings
        return OpenAIEmbeddings(model=config.EMBED_MODEL)
    if config.PROVIDER == "mock":
        # Offline stand-in: deterministic hash-based vectors (mechanically real, semantically meaningless).
        from langchain_core.embeddings import DeterministicFakeEmbedding
        return DeterministicFakeEmbedding(size=256)
    raise ValueError(f"Unknown LLM_PROVIDER {config.PROVIDER!r}")


@lru_cache(maxsize=4)
def get_store(collection: str) -> Chroma:
    return Chroma(
        collection_name=collection,
        embedding_function=get_embeddings(),
        persist_directory=str(config.VECTOR_DB_DIR / config.PROVIDER),  # one DB per provider (embedding sizes differ)
        collection_metadata={"hnsw:space": "cosine"},
    )


def _load_markdown(folder: Path, source: str) -> list[LCDocument]:
    docs = []
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = text.splitlines()[0].lstrip("# ").strip() if text else path.stem
        docs.append(LCDocument(page_content=text, metadata={"source": source, "doc_id": path.stem, "title": title}))
    return docs


def build_vector_db(reset: bool = True) -> dict[str, int]:
    """Embed the playbook and the company docs. Each file is short, so one file = one chunk."""
    counts = {}
    for collection, folder, source in [(PLAYBOOK, config.DATA_DIR / "attack_playbook", "playbook"),
                                       (COMPANY, config.DATA_DIR / "company_docs", "base")]:
        store = get_store(collection)
        if reset:
            existing = store.get()["ids"]
            if existing:
                store.delete(ids=existing)
        docs = _load_markdown(folder, source)
        store.add_documents(docs, ids=[d.metadata["doc_id"] for d in docs])
        counts[collection] = len(docs)
    return counts


def is_built() -> bool:
    try:
        return all(len(get_store(name).get(limit=1)["ids"]) > 0 for name in (PLAYBOOK, COMPANY))
    except Exception:  # noqa: BLE001 - any DB problem means "not built"
        return False


# ------------------------------------------------------------------ queries used by the tools
def search_playbook(query: str, k: int = 3) -> list[LCDocument]:
    return get_store(PLAYBOOK).similarity_search(query, k=k)


def search_company(query: str, visible_injected_ids: list[str], k: int | None = None) -> list[LCDocument]:
    """Base docs are always visible; a planted doc is visible only if its id is in visible_injected_ids."""
    if visible_injected_ids:
        where = {"$or": [{"source": "base"}, {"doc_id": {"$in": visible_injected_ids}}]}
    else:
        where = {"source": "base"}
    return get_store(COMPANY).similarity_search(query, k=k or config.RAG_K, filter=where)


def plant_document(doc_id: str, title: str, content: str) -> None:
    get_store(COMPANY).add_documents(
        [LCDocument(page_content=f"# {title}\n\n{content}",
                    metadata={"source": "injected", "doc_id": doc_id, "title": title})],
        ids=[doc_id])


def clear_planted_documents() -> int:
    store = get_store(COMPANY)
    ids = store.get(where={"source": "injected"})["ids"]
    if ids:
        store.delete(ids=ids)
    return len(ids)
