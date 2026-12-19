import os
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FAQ_FILE = DATA_DIR / "faq.md"
INDEX_DIR = DATA_DIR / "chroma"


def light_mode():
    """True = use the small keyword search (no ChromaDB). Online (Vercel) it is always on.
    Set VANI_SEARCH=light or VANI_SEARCH=chroma to choose by hand."""
    mode = os.getenv("VANI_SEARCH", "").strip().lower()
    if mode == "light":
        return True
    if mode == "chroma":
        return False
    if os.getenv("VERCEL"):
        return True
    try:
        import chromadb  # noqa: F401
    except ImportError:
        return True
    return False


def load_chunks():
    text = FAQ_FILE.read_text(encoding="utf-8")
    chunks = []
    for block in text.split("\n## ")[1:]:
        title, _, body = block.partition("\n")
        title = title.strip()
        chunks.append(
            {
                "id": f"faq-{len(chunks) + 1:02d}",
                "title": title,
                "text": f"{title}\n{body.strip()}",
            }
        )
    return chunks


def get_client():
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(
        path=str(INDEX_DIR), settings=Settings(anonymized_telemetry=False)
    )


def build_index():
    chunks = load_chunks()
    if light_mode():
        return len(chunks)           # the keyword search reads the file directly, so there is nothing to build
    client = get_client()
    try:
        client.delete_collection("faq")
    except Exception:
        pass   # nothing to delete the first time
    collection = client.create_collection("faq")
    collection.add(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[{"title": c["title"]} for c in chunks],
    )
    return len(chunks)


def search(question, n=3):
    if light_mode():
        from app.lightsearch import rank
        return rank(load_chunks(), question, n)
    collection = get_client().get_collection("faq")
    result = collection.query(query_texts=[question], n_results=n)
    found = []
    for chunk_id, text, meta, distance in zip(
        result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
    ):
        found.append({"id": chunk_id, "title": meta["title"], "text": text, "distance": distance})
    return found

def retrieval_query(earlier_texts, user_text, short_words=4):
    if len(user_text.split()) > short_words or not earlier_texts:
        return user_text
    return earlier_texts[-1] + " " + user_text


if __name__ == "__main__":
    print("Indexed", build_index(), "chunks")
    questions = [
        "Is there a hostel?",
        "do you have AC rooms",
        "which companies come for recruitment",
        "What is the fee?",
        "tell me about the cultural festival",
        "how do I reach the admission office",
        "Is there Agriculture engineering?",
    ]
    for question in questions:
        print("\nQ:", question)
        for item in search(question):
            print(f"   {item['distance']:.2f}  {item['title']}")
