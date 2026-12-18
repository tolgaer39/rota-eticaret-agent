"""Hafta 5 ajanları, Rota paneli ve ortak değerlendirme arayüzü."""

import sys
import time
import os
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
for folder in ("groqcompat", "groq"):
    path = ROOT.parent / ".cache" / folder
    if path.is_dir():
        sys.path.append(str(path))
from asistan import cevapla, onayla
from asistan.ayarlar import ayar
from asistan.maskeleme import maskele
from asistan.self_check import deterministik_kontroller
from asistan.izleme import iz_maliyeti
from agent import ask


def availability():
    try:
        models = httpx.get(
            ayar("OLLAMA_URL").rstrip("/") + "/api/tags", timeout=3
        ).json()["models"]
        names = {m["name"].removesuffix(":latest") for m in models}
        missing = [
            ayar(k)
            for k in ("OLLAMA_MODEL", "EMBED_MODEL")
            if ayar(k).removesuffix(":latest") not in names
        ]
        return "Eksik model · " + ", ".join(missing) if missing else ""
    except (httpx.HTTPError, KeyError, ValueError):
        return "Ollama servisine ulaşılamadı."


def safe_demo(db, question, owner="M001", memory=None, multi=False, vector=False):
    result = ask(db, maskele(question), owner, memory, multi, False, vector)
    issues = deterministik_kontroller(result["answer"], [])
    if issues:
        result.update(
            action=None,
            answer="Yanıt güvenlik kontrolünden geçmedi.",
            behavior="temsilciye_aktar",
        )
    result["trace"].append("Yanıt denetimi · " + ("engellendi" if issues else "geçti"))
    return result


def display_response(raw, elapsed, mode):
    pending = raw["onay_bekliyor"]
    return dict(
        answer="Yanıt operatör kontrolünde." if pending else raw["yanit"],
        draft=raw["yanit"] if pending else "",
        pending=pending,
        thread=raw["oturum_id"],
        behavior=raw["davranis"],
        trace=["Hafta 5 · " + mode] + raw["adimlar"],
        sources=raw["kaynaklar"],
        tools=raw["kullanilan_araclar"],
        ms=round(elapsed * 1000, 1),
        cost=iz_maliyeti(raw["iz"]),
        action=None,
        no=None,
        mode=mode,
    )


def run_course(question, multi, thread=None, provider="yerel"):
    start = time.perf_counter()
    mode = "cok" if multi else "tek"
    raw = cevapla(question, "M001", model_turu=provider, mod=mode, oturum_id=thread)
    result = display_response(raw, time.perf_counter() - start, mode)
    result["provider"] = provider
    if provider == "groq":
        result["cost"].pop("maliyet_usd", None)
        result["trace"].insert(0, "Groq")
    return result


def review(r, accept):
    start = time.perf_counter()
    raw = onayla(r["thread"], accept, "Rota operatörü")
    return display_response(raw, time.perf_counter() - start, r["mode"])


def compare(live=False, provider="yerel"):
    from eval.calistir import satirlari_sec, degerlendir, metrikler
    from store_db import connect, evaluation_db

    if live and provider == "yerel":
        error = availability()
        if error:
            raise RuntimeError(error)
    cases = satirlari_sec("alan", "T25" if live and provider == "groq" else "")
    reports = []
    for mode in ("tek", "cok"):
        if live and provider == "groq" and mode == "cok":
            time.sleep(60)  # Ölçüm dışında, iki akış arasında kota aralığı
        db = connect(":memory:")

        def run(row):
            if live:
                return cevapla(
                    row["talep"],
                    row["musteri_no"],
                    model_turu=provider,
                    mod=mode,
                    oturum_id=row.get("oturum_id"),
                )
            r = safe_demo(db, row["talep"], row["musteri_no"], multi=mode == "cok")
            return dict(
                kategori=r["category"],
                ikinci_konu=r["second"],
                davranis=r["behavior"],
                yanit=r["answer"],
                kullanilan_araclar=r["tools"],
                kaynaklar=r["sources"],
                getirilen_kaynaklar=r["sources"],
                adimlar=r["trace"],
            )

        with evaluation_db():
            scores, _ = degerlendir(cases, run, sessiz=True)
        db.close()
        metrics = metrikler(scores)
        if provider == "groq":
            metrics["Maliyet / talep (USD)"] = None
        if not live:
            metrics["Token / talep"] = metrics["Maliyet / talep (USD)"] = None
        reports.append(
            {
                "Akış": mode,
                "Örnek": len(scores),
                "Hatalı çağrı": sum(bool(s.get("hata")) for s in scores),
                **metrics,
            }
        )
    return reports


if __name__ == "__main__":
    import json

    live = "--model" in sys.argv
    result = compare(live)
    output = json.dumps(result, ensure_ascii=False, indent=2)
    print(output)
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "logs" / ("model_rapor.json" if live else "demo_rapor.json")).write_text(
        output, encoding="utf8"
    )
