"""Ayarları .env'den okur ve model nesnelerini üretir (Hafta 1).
Model adı, adres ve anahtar asla koda yazılmaz; hepsi buradan, .env üzerinden gelir.
Diğer tüm dosyalar modeli `model_getir("yerel" | "bulut" | "guclu")` ile alır.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJE_KOKU = Path(__file__).resolve().parents[2]
import sys
if str(PROJE_KOKU) not in sys.path:
    sys.path.insert(0,str(PROJE_KOKU))
load_dotenv(PROJE_KOKU / ".env")
if os.getenv("ALAN","").strip() in ("","alan.yaml","../alan.yaml"):
    package = PROJE_KOKU / "alan" / "alan.yaml"
    os.environ["ALAN"] = str(package if package.is_file() else PROJE_KOKU.parent / "alan.yaml")
os.environ.setdefault("OLLAMA_URL", "http://localhost:11434")
os.environ.setdefault("OLLAMA_MODEL", os.getenv("MODEL", "qwen3.5:4b"))
os.environ.setdefault("EMBED_MODEL", "bge-m3")

# .env'deki "host.docker.internal" adresi sadece container içinden çözülür. Container dışında
# (ör. Mac'te .venv ile) aynı makinedeki Ollama'ya localhost üzerinden ulaşılır. Böylece .env'yi
# değiştirmeden proje hem container'da hem lokalde çalışır. (/.dockerenv: Docker container'ı işareti)
if not Path("/.dockerenv").exists() and "host.docker.internal" in os.getenv("OLLAMA_URL", ""):
    os.environ["OLLAMA_URL"] = os.environ["OLLAMA_URL"].replace("host.docker.internal", "localhost")

# Kurumsal proxy: bilgisayarda HTTP_PROXY tanımlıysa Python, yerel servislere (mock API, Ollama) giden
# istekleri de proxy'ye gönderir; proxy bu adreslere ulaşamaz ve 503 döner. Yerel adresleri proxy dışında
# tutuyoruz. Buluta (Claude) giden istekler proxy'yi kullanmaya devam eder.
YEREL_ADRESLER = ["localhost", "127.0.0.1", "host.docker.internal", "ollama"]
for _degisken in ("NO_PROXY", "no_proxy"):
    _mevcut = [a.strip() for a in os.getenv(_degisken, "").split(",") if a.strip()]
    os.environ[_degisken] = ",".join(_mevcut + [a for a in YEREL_ADRESLER if a not in _mevcut])


def ayar(ad: str) -> str:
    """.env'deki bir değeri okur; boşsa anlaşılır bir hata verir."""
    deger = os.getenv(ad, "").strip()
    if not deger:
        raise RuntimeError(f"{ad} tanımlı değil. .env dosyasını kontrol edin (.env.example'a bakın).")
    return deger


from contextvars import ContextVar
from contextlib import contextmanager

_session_key = ContextVar("groq_key", default="")

@contextmanager
def groq_session(key,model=""):
    token=_session_key.set((key.strip(),model))
    try:
        yield
    finally:
        _session_key.reset(token)


def model_getir(tur: str = "yerel"):
    """LangChain sohbet modeli döner.

    tur="yerel"  -> Ollama (OLLAMA_MODEL), ücretsiz, makinede çalışır
    tur="bulut"  -> Claude (CLAUDE_MODEL)
    tur="guclu"  -> Claude (CLAUDE_MODEL_GUCLU), zor görevler için
    """
    if tur == "groq":
        from langchain_groq import ChatGroq
        key,selected=_session_key.get() or ("","")
        return ChatGroq(model=selected or os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b",
                        api_key=key or ayar("GROQ_API_KEY"),
                        temperature=0, max_retries=0, timeout=30)
    if tur == "yerel":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=ayar("OLLAMA_MODEL"),
            base_url=ayar("OLLAMA_URL"),
            temperature=0,     # sınıflandırmada tekrarlanabilir sonuç istiyoruz
            reasoning=False,   # qwen3.5'in "düşünme" modunu kapatır; Hafta 1 için hızlı yanıt yeterli
            # Hafta 5: bağlam penceresi. Ollama varsayılanı 4096 token; taslak ve self-check istemi bunu aşınca model
            # çıktısı yarıda kesiliyor ve "XML syntax error ... unexpected EOF" ile "taslak üretilemedi" oluyordu.
            num_ctx=int(os.getenv("OLLAMA_NUM_CTX", "8192")),
        )

    if tur in ("bulut", "guclu"):
        from langchain_anthropic import ChatAnthropic

        ayar("ANTHROPIC_API_KEY")  # yoksa erken ve anlaşılır hata
        # Not: Güncel Claude modelleri temperature ayarını kabul etmez; bu yüzden göndermiyoruz.
        return ChatAnthropic(
            model=ayar("CLAUDE_MODEL" if tur == "bulut" else "CLAUDE_MODEL_GUCLU"),
            max_tokens=4096,
        )

    raise ValueError(f"Bilinmeyen model türü: {tur!r}. 'yerel', 'bulut' veya 'guclu' olmalı.")


def embedding_getir():
    """Metinleri vektöre çeviren embedding modeli (Hafta 3'te FAISS ile kullanılır)."""
    from langchain_ollama import OllamaEmbeddings

    return OllamaEmbeddings(model=ayar("EMBED_MODEL"), base_url=ayar("OLLAMA_URL"))



