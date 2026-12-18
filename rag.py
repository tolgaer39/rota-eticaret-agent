import os
from functools import lru_cache
import yaml
from store_db import AREA

URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
MODEL = os.getenv("MODEL", "qwen3.5:4b")


@lru_cache
def documents():
    docs = {}
    for p in AREA["prosedur_klasoru"].glob("*/*.md"):
        _, meta, body = p.read_text(encoding="utf8").split("---", 2)
        if yaml.safe_load(meta)["gizlilik"] == "musteri":
            docs[p.stem] = (
                body.strip().split("\n", 1)[-1],
                p.relative_to(AREA["prosedur_klasoru"]).as_posix(),
            )
    return docs


@lru_cache
def index():
    import faiss
    import numpy as np
    from langchain_ollama import OllamaEmbeddings

    embed = OllamaEmbeddings(
        model="bge-m3", base_url=URL, client_kwargs={"timeout": 30}
    )
    vectors = np.array(
        embed.embed_documents([k + " " + v[0] for k, v in documents().items()]),
        dtype="float32",
    )
    faiss.normalize_L2(vectors)
    idx = faiss.IndexFlatIP(vectors.shape[1])
    idx.add(vectors)
    return idx, embed


@lru_cache(maxsize=128)
def retrieve(topic, question, vector):
    docs = documents()
    if vector:
        try:
            import numpy as np

            idx, embed = index()
            _, hits = idx.search(
                np.array([embed.embed_query(question)], dtype="float32"), 1
            )
            if list(docs)[hits[0][0]] == topic:
                return (*docs[topic], "BGE-M3 + FAISS")
        except Exception:
            return (*docs[topic], "Vektör servisi hatası · konu eşleştirme")
    return (*docs[topic], "Konu eşleştirme")

