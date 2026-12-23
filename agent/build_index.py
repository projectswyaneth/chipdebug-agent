"""Phase 6a: put the knowledge notes into ChromaDB (this is the 'R' in RAG).

    python agent/build_index.py

Every '## section' becomes one chunk. The text is turned into a vector by
  * nomic-embed-text through Ollama, if it is available, or
  * TF-IDF (classic word statistics, works offline).
"""
import re
import sys
from pathlib import Path

import chromadb
import joblib
from chromadb.config import Settings
from sklearn.feature_extraction.text import TfidfVectorizer

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm  # noqa: E402

HERE = Path(__file__).resolve().parent
INDEX = HERE / "index"


def client():
    return chromadb.PersistentClient(str(INDEX), settings=Settings(anonymized_telemetry=False))


def load_chunks():
    ids, texts = [], []
    for f in sorted((HERE / "knowledge").glob("*.md")):
        for part in re.split(r"^## ", f.read_text(), flags=re.M)[1:]:
            title = part.split("\n", 1)[0].strip()
            ids.append(f"{f.stem}#{title.split(':')[0]}")
            texts.append(part.strip())
    return ids, texts


def build(method=None):
    ids, texts = load_chunks()
    method = method or ("ollama" if llm.has_model(llm.EMBED) else "tfidf")
    INDEX.mkdir(exist_ok=True)
    if method == "ollama":
        vectors = llm.embed(["search_document: " + t for t in texts])
    else:
        vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english",
                              token_pattern=r"[A-Za-z_]\w+").fit(texts)
        joblib.dump(vec, INDEX / "tfidf.joblib")
        vectors = vec.transform(texts).toarray().tolist()
    c = client()
    if "notes" in [x.name for x in c.list_collections()]:
        c.delete_collection("notes")
    col = c.create_collection("notes", metadata={"method": method, "hnsw:space": "cosine"})
    col.add(ids=ids, documents=texts, embeddings=vectors)
    return len(ids), method


def search(query, k=4):
    """Returns the k most relevant notes as [(id, text, similarity)]."""
    try:
        col = client().get_collection("notes")
    except Exception as e:
        raise SystemExit("No knowledge index yet. Run: python agent/build_index.py") from e
    if col.metadata["method"] == "ollama":
        q = llm.embed(["search_query: " + query])
    else:
        q = joblib.load(INDEX / "tfidf.joblib").transform([query]).toarray().tolist()
    r = col.query(query_embeddings=q, n_results=k)
    return [(i, d, 1 - s) for i, d, s in zip(r["ids"][0], r["documents"][0], r["distances"][0])]


if __name__ == "__main__":
    n, method = build()
    print(f"Indexed {n} notes with {method} vectors")
