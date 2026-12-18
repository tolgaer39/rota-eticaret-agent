"""Çok ajanlı akış: planlayıcı (planner) ve uzman ajanlar (worker) (Hafta 5).
Planlayıcı talebi alt görevlere böler ve her alt görevi bir uzmana verir; kendisi araç çağırmaz.
Her uzman (kart, hesap, kredi, eft) SADECE kendi kategorisinin araçlarını ve prosedürlerini görür.
Uzmanların bulguları birleştirilir; ortak katmanlar (taslak, self-check, risk, insan onayı) Hafta 4'teki
düğümlerin AYNISIDIR ve birleşmiş yanıta BİR KEZ uygulanır (ajan.py'den alınır, burada tekrar yazılmaz).

  talep -> sınıflandır -> PLANLA -> uzman, uzman, ... (paralel) -> BİRLEŞTİR -> taslak -> self-check -> risk -> onay

Kullanım: cevapla(talep, musteri_no, mod="cok") ya da  python -m asistan.cok_ajan "talep" M0031 [--model bulut]
"""

import sys
from typing import Annotated, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send
from pydantic import BaseModel, Field

from asistan import ajan
from asistan.ajan import Durum, adim_ekle, arac_setini_sec, cagrilari_calistir
from asistan.ayarlar import model_getir
from asistan.gunluk import log
from asistan.izleme import olay_ekle
from asistan.kategoriler import KATEGORILER
from asistan.sablonlar import mesajlar

UZMAN_ADIM_LIMITI = 4    # bir uzmanın en fazla kaç model çağrısı yapabileceği (kural 5)
TOPLAM_ADIM_LIMITI = 10  # bütün uzmanların toplamı: 3 uzman varsa her biri en fazla 3 adım alır
EN_FAZLA_UZMAN = 3       # bir talepte en fazla kaç uzman çalışır


# ---------------------------------------------------------------------------
# Durum: tek ajanın durumu + plan ve uzman sonuçları
# ---------------------------------------------------------------------------

def sonuclari_topla(eski: list | None, yeni: list | None) -> list:
    """Paralel çalışan uzmanların sonuçlarını tek listede toplar. None gelirse liste sıfırlanır (yeni tur)."""
    return [] if yeni is None else (eski or []) + yeni


class CokDurum(Durum, total=False):
    plan: dict                  # planlayıcının çıktısı: gerekçe ve alt görevler
    # Annotated + toplayıcı: aynı anda biten uzmanların sonuçları birbirinin üstüne yazılmasın, eklensin
    uzman_sonuclari: Annotated[list[dict], sonuclari_topla]


# ---------------------------------------------------------------------------
# 1) Sınıflandırma: tek ajanınkiyle aynı; sadece "ajana git" yerine "planla"ya gider
# ---------------------------------------------------------------------------

def siniflandir_dugumu(durum: CokDurum, config: RunnableConfig) -> Command[
        Literal["hazir_yanit", "netlestir", "temsilciye_aktar", "planla"]]:
    komut = ajan.siniflandir_dugumu(durum, config)
    hedef = "planla" if komut.goto == "ajan_hazirla" else komut.goto
    return Command(update={**komut.update, "uzman_sonuclari": None}, goto=hedef)  # None: önceki turun sonuçlarını sil


# ---------------------------------------------------------------------------
# 2) Planlayıcı (planner): araç çağırmaz, sadece görev dağıtır
# ---------------------------------------------------------------------------

UzmanAdi = Literal[tuple(KATEGORILER)]


class AltGorev(BaseModel):
    uzman: UzmanAdi = Field(description="Bu alt görevi yapacak uzman")
    gorev: str = Field(description="Uzmanın neyi bulması gerektiği, tek cümle")


class Plan(BaseModel):
    """Planlayıcının yapılandırılmış çıktısı. Önce gerekçe, sonra görevler."""

    gerekce: str = Field(description="Talebin hangi konuları içerdiği, tek cümle")
    alt_gorevler: list[AltGorev] = Field(description="Her konu için bir alt görev (en fazla 3)")


def uzman_listesi() -> str:
    """Planlayıcının gördüğü uzman tanıtımı: açıklama ve araçlar (kategoriler.py'den)."""
    return "\n".join(f"- {ad}: {k['aciklama']} Araçları: {', '.join(k['araclar'])}." for ad, k in KATEGORILER.items())


def plani_duzelt(plan: Plan | None, durum: CokDurum) -> list[dict]:
    """Modelin planını kurallara uydurur (kod, modele güvenmez):
    sınıflandırıcının ana ve ikinci konusu planda olmalı, aynı uzman iki kez olmamalı, en fazla EN_FAZLA_UZMAN.
    Planlayıcı çalışamadıysa (plan None) sınıflandırıcının konularıyla basit bir plan kurulur."""
    talep = "\n".join(durum["talepler"])
    gorevler = {}
    for alt in (plan.alt_gorevler if plan else []):
        gorevler.setdefault(alt.uzman, alt.gorev)
    for zorunlu in (durum["kategori"], durum.get("ikinci_konu")):
        if zorunlu in KATEGORILER and zorunlu not in gorevler:
            gorevler[zorunlu] = f"Talebin {zorunlu} ile ilgili kısmı için bilgi topla: {talep}"
    # Ana konu her zaman ilk sırada; sonra planlayıcının sırası
    sira = [durum["kategori"]] + [u for u in gorevler if u != durum["kategori"]]
    return [{"uzman": u, "gorev": gorevler[u]} for u in sira if u in gorevler][:EN_FAZLA_UZMAN]


def planla_dugumu(durum: CokDurum, config: RunnableConfig) -> Command:
    """Planı kurar ve her alt görev için bir uzman başlatır (Send: aynı düğümü farklı girdilerle paralel çalıştırır)."""
    model_turu = config["configurable"].get("model_turu", "yerel")
    yontem = "function_calling" if model_turu in ("yerel","groq") else "json_schema"
    istem = mesajlar("planlayici", model_turu, uzmanlar=uzman_listesi(), en_fazla=EN_FAZLA_UZMAN,
                     talep="\n".join(durum["talepler"]), kategori=durum["kategori"],
                     ikinci_konu=durum.get("ikinci_konu") or "yok")
    plan = None
    for deneme in (1, 2):  # yapılandırılmış çıktı ara sıra bozuk gelir (taslak düğümündeki gibi bir kez daha dene)
        try:
            plan = model_getir(model_turu).with_structured_output(Plan, method=yontem).invoke(istem)
            break
        except Exception as e:  # iki kez de okunamazsa sınıflandırıcının konularıyla devam (plani_duzelt)
            log.warning("plan okunamadı (deneme %d): %s: %s", deneme, type(e).__name__, str(e)[:150])
    gorevler = plani_duzelt(plan, durum)
    limit = min(UZMAN_ADIM_LIMITI, TOPLAM_ADIM_LIMITI // len(gorevler))  # toplam limit uzmanlara paylaştırılır
    gerekce = plan.gerekce if plan else "plan okunamadı; sınıflandırıcının konuları kullanıldı"
    adimlar = adim_ekle(durum, f"plan: {gerekce} -> " + "; ".join(f"{g['uzman']}: {g['gorev']}" for g in gorevler))
    olay_ekle("plan", gerekce=gerekce, gorevler=gorevler, uzman_adim_limiti=limit)
    gonderiler = [Send("uzman", {"uzman": g["uzman"], "gorev": g["gorev"], "adim_limiti": limit,
                                 "talepler": durum["talepler"], "musteri_no": durum["musteri_no"]}) for g in gorevler]
    return Command(update={"plan": {"gerekce": gerekce, "gorevler": gorevler},
                           "uzmanlar": [g["uzman"] for g in gorevler], "adimlar": adimlar}, goto=gonderiler)


# ---------------------------------------------------------------------------
# 3) Uzman (worker): kendi araçlarıyla kısa bir ajan döngüsü
# ---------------------------------------------------------------------------

def uzman_dugumu(girdi: dict, config: RunnableConfig) -> dict:
    """Bir uzman: planlayıcının alt görevi için SADECE kendi kategorisinin araçlarıyla bilgi toplar.
    Döngü tek ajandakiyle aynı mantık (model -> araç -> model ...), ama burada tek fonksiyonda okunur.
    Sonucu uzman_sonuclari listesine EKLER (paralel uzmanlar birbirini ezmez)."""
    uzman, limit, musteri_no = girdi["uzman"], girdi["adim_limiti"], girdi["musteri_no"]
    model_turu = config["configurable"].get("model_turu", "yerel")
    araclar = arac_setini_sec({"kategori": uzman}, config["configurable"]["arac_havuzu"])  # sadece kendi araçları
    (_, sistem), (_, kullanici) = mesajlar("uzman", model_turu, uzman=uzman, gorev=girdi["gorev"],
                                           adim_limiti=limit, talep="\n".join(girdi["talepler"]))
    sohbet = [SystemMessage(sistem), HumanMessage(kullanici)]
    model = model_getir(model_turu).bind_tools(list(araclar.values()))
    sonuc = {"uzman": uzman, "gorev": girdi["gorev"], "araclar": list(araclar), "kullanilan": [], "getirilen": [],
             "adimlar": [], "adim_sayisi": 0, "durum": "adim_limiti", "not": ""}

    for adim in range(1, limit + 1):
        sonuc["adim_sayisi"] = adim
        if adim == limit and adim > 1:  # son adım: küçük modeller araç çağırmayı bırakmayabiliyor; açıkça söylüyoruz
            sohbet.append(HumanMessage("Bu son adımın. Araç çağırma; şimdiye kadar topladıklarınla bulgularını yaz."))
        try:  # metadata: izde bu model çağrısının hangi uzmana ait olduğu görünsün
            cevap: AIMessage = model.invoke(sohbet, config={"metadata": {"uzman": uzman}})
        except Exception as e:
            sonuc.update(durum="hata", hata=f"model hatası: {type(e).__name__}")
            break
        sohbet.append(cevap)
        if not (cevap.tool_calls or cevap.invalid_tool_calls):  # araç istemedi: bulgularını yazdı
            sonuc.update(durum="tamam", **{"not": cevap.text})
            sonuc["adimlar"].append(f"{uzman} uzmani adim {adim}: bulgular yazildi")
            break
        sonuc["adimlar"].append(f"{uzman} uzmani adim {adim}: " + ", ".join(f"{c['name']}({c['args']})" for c in cevap.tool_calls))
        calisma = cagrilari_calistir(sohbet, araclar, musteri_no, [uzman])  # prosedür araması sadece kendi klasöründe
        sonuc["kullanilan"] += calisma["kullanilan"]
        sonuc["getirilen"] += calisma["getirilen"]
        sonuc["adimlar"] += [f"{uzman}: {a}" for a in calisma["adimlar"]]
        if calisma["hata"]:
            sonuc.update(durum="hata", hata=f"araç hatası: {calisma['hata']}")
            break
        sohbet += calisma["mesajlar"]

    sonuc["mesajlar"] = [m for m in sohbet[2:] if not isinstance(m, HumanMessage)]  # araç çağrıları, çıktıları, not
    olay_ekle("uzman", ad=uzman, durum=sonuc["durum"], adim=sonuc["adim_sayisi"], araclar=sonuc["kullanilan"])
    return {"uzman_sonuclari": [sonuc]}


# ---------------------------------------------------------------------------
# 4) Birleştir: kod (model yok). Uzmanların bulguları tek dosyada; yanıtı Hafta 4'ün taslak düğümü yazar.
# ---------------------------------------------------------------------------

def birlestir_dugumu(durum: CokDurum) -> Command[Literal["taslak", "temsilciye_aktar"]]:
    """Uzman sonuçlarını taslak düğümünün beklediği biçime getirir: tüm araç çıktıları + uzman notları tek mesajda.
    Bir uzman işini bitiremediyse (adım limiti, servis hatası) güvenli taraf: temsilci."""
    sira = {u: i for i, u in enumerate(durum.get("uzmanlar", []))}
    sonuclar = sorted(durum.get("uzman_sonuclari", []), key=lambda s: sira.get(s["uzman"], 99))
    adimlar = durum["adimlar"]
    for s in sonuclar:
        for satir in s["adimlar"]:
            adimlar = adim_ekle({**durum, "adimlar": adimlar}, satir)
    guncelleme = {
        # taslak_baglami() araç çıktılarını ve son mesajı (ajanın notu) buradan okur
        "mesajlar": [m for s in sonuclar for m in s["mesajlar"][:-1] if s["durum"] == "tamam"] + [AIMessage(
            "\n\n".join(f"## {s['uzman']} uzmanının bulguları\n{s['not'] or '(not yok)'}" for s in sonuclar))],
        "kullanilan_araclar": [a for s in sonuclar for a in s["kullanilan"]],
        "getirilen_parcalar": [p for s in sonuclar for p in s["getirilen"]],
    }
    toplam = sum(s["adim_sayisi"] for s in sonuclar)
    eksik = [f"{s['uzman']} ({s.get('hata') or 'adım limiti'})" for s in sonuclar if s["durum"] != "tamam"]
    if eksik:
        return Command(goto="temsilciye_aktar", update={**guncelleme, "aktarim_nedeni": f"uzman tamamlayamadı: {', '.join(eksik)}",
                       "adimlar": adim_ekle({**durum, "adimlar": adimlar}, f"birlestir: eksik uzman {', '.join(eksik)} -> temsilci")})
    return Command(goto="taslak", update={**guncelleme, "adimlar": adim_ekle(
        {**durum, "adimlar": adimlar}, f"birlestir: {len(sonuclar)} uzman, toplam {toplam} adim -> taslak")})


# ---------------------------------------------------------------------------
# Grafı kur: yeni düğümler + Hafta 2-4'ün düğümleri (ajan.py'den, değiştirilmeden)
# ---------------------------------------------------------------------------

def graf_olustur():
    g = StateGraph(CokDurum)
    g.add_node("baslat", ajan.baslat_dugumu)
    g.add_node("siniflandir", siniflandir_dugumu)
    g.add_node("hazir_yanit", ajan.hazir_yanit_dugumu)
    g.add_node("netlestir", ajan.netlestir_dugumu)
    g.add_node("planla", planla_dugumu)            # YENİ
    g.add_node("uzman", uzman_dugumu)              # YENİ (her alt görev için ayrı çalışır)
    g.add_node("birlestir", birlestir_dugumu)      # YENİ
    g.add_node("taslak", ajan.taslak_dugumu)
    g.add_node("self_check", ajan.self_check_dugumu)
    g.add_node("risk_kontrolu", ajan.risk_kontrolu_dugumu)
    g.add_node("insan_onayi", ajan.insan_onayi_dugumu)
    g.add_node("yanitla", ajan.yanitla_dugumu)
    g.add_node("temsilciye_aktar", ajan.temsilciye_aktar_dugumu)

    g.add_edge(START, "baslat")
    g.add_edge("baslat", "siniflandir")
    g.add_edge("uzman", "birlestir")  # birlestir, bütün uzmanlar bitince BİR KEZ çalışır
    for son in ("hazir_yanit", "netlestir", "yanitla", "temsilciye_aktar"):
        g.add_edge(son, END)
    return g.compile(checkpointer=InMemorySaver())


GRAF = graf_olustur()


if __name__ == "__main__":
    import argparse

    from asistan.ajan import cevapla

    parser = argparse.ArgumentParser(description="Asistanı çok ajan modunda tek bir talep için çalıştırır")
    parser.add_argument("talep")
    parser.add_argument("musteri_no")
    parser.add_argument("--model", default="yerel", choices=["yerel", "bulut", "guclu"])
    args = parser.parse_args()
    sonuc = cevapla(args.talep, args.musteri_no, args.model, mod="cok")
    print("\n".join(f"  - {a}" for a in sonuc["adimlar"]))
    print(f"\n{sonuc['kategori']} / {sonuc['davranis']}  uzmanlar: {sonuc['uzmanlar']}  araçlar: {sonuc['kullanilan_araclar']}")
    print(f"Yanıt: {sonuc['yanit']}")
    sys.exit(0)
