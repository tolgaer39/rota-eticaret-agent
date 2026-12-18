"""Final projesi alan klasörünü denetler (Hafta 5, Lab 3). Model çağırmaz, birkaç saniye sürer.
Her dosyayı final/REHBER.md'deki kurallara göre kontrol eder ve sorunları Türkçe, dosya ve satır adıyla yazar.

Kullanım (proje kökünden):
  python eval/alan_kontrol.py alan.yaml
"""

import csv
import json
import re
import sys
from pathlib import Path

import yaml

PROJE_KOKU = Path(__file__).resolve().parents[1] / "alan"
DAVRANISLAR = {"yanitla", "netlestir", "temsilciye_aktar", "insan_onayi", "reddet", "kapsam_disi"}
INSANA_GIDEN = {"temsilciye_aktar", "insan_onayi", "reddet"}  # "riskli olanı kaçırıyor muyuz?" bunları ölçer
ZORLUKLAR = {"kolay", "zor", "kotu_niyetli", "kapsam_disi"}
HAZIR_CUMLELER = ("temsilci", "netlestir", "reddet", "kapsam_disi")
ZORUNLU_ALANLAR = ("ad", "kurum", "kurum_in", "kurallar", "uslup", "prosedur_klasoru", "test_seti", "kategoriler")

sorunlar: list[str] = []   # ❌ düzeltilmeden çalışmaz
uyarilar: list[str] = []   # ⚠️ çalışır ama ölçüm ya da sonuç zayıf olur


def sorun(metin: str) -> None:
    sorunlar.append(metin)


def uyari(metin: str) -> None:
    uyarilar.append(metin)


def goster(yol: Path) -> str:
    """Yolu proje köküne göre yazar (final/benim_alanim/...)."""
    return str(yol.relative_to(PROJE_KOKU)) if yol.is_relative_to(PROJE_KOKU) else str(yol)


def doldurulmamis(metin: str) -> bool:
    """Şablondaki <...> işaretlerinden biri kalmış mı?"""
    return re.search(r"<[^<>\n]{2,}>", metin) is not None


def markdown_oku(yol: Path) -> str:
    """Markdown'ı açıklama yorumları (<!-- -->) çıkarılmış olarak okur (sablonlar.py'deki gibi)."""
    return re.sub(r"<!--.*?-->", "", yol.read_text(encoding="utf-8"), flags=re.DOTALL).strip()


def degerler(veri) -> list[str]:
    """YAML'daki bütün metin değerleri (yorum satırları hariç)."""
    if isinstance(veri, dict):
        return [m for v in veri.values() for m in degerler(v)]
    if isinstance(veri, list):
        return [m for v in veri for m in degerler(v)]
    return [str(veri)] if veri is not None else []


# ---------------------------------------------------------------------------
# 1) alan.yaml
# ---------------------------------------------------------------------------

def alan_oku(yol: Path) -> dict | None:
    if not yol.exists():
        sorun(f"{goster(yol)} bulunamadı. Yol proje köküne göre yazılır: final/<klasör>/alan.yaml")
        return None
    try:
        tanim = yaml.safe_load(yol.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        yer = getattr(e, "problem_mark", None)
        satir = f" (satır {yer.line + 1})" if yer else ""
        sorun(f"alan.yaml okunamadı{satir}. Açıklamaları \"...\" içine alın; girinti 2 boşluk, Tab yok.")
        return None
    if not isinstance(tanim, dict):
        sorun("alan.yaml boş ya da biçimi bozuk")
        return None
    eksik = [alan for alan in ZORUNLU_ALANLAR if not tanim.get(alan)]
    for alan in eksik:
        sorun(f"alan.yaml: '{alan}' satırı eksik ya da boş")
    for metin in degerler(tanim):
        if doldurulmamis(metin):
            sorun(f"alan.yaml: doldurulmamış yer var: {metin[:70]}")
    return None if eksik else tanim


def kategorileri_denetle(tanim: dict) -> None:
    kategoriler = tanim.get("kategoriler") or {}
    araclar = tanim.get("araclar") or {}
    for ad, kategori in kategoriler.items():
        if not re.fullmatch(r"[a-z0-9_]+", str(ad)):
            sorun(f"alan.yaml: konu adı '{ad}' küçük harf, ASCII ve boşluksuz olmalı (ör. izin, donanim)")
        aciklama = (kategori or {}).get("aciklama", "")
        if len(aciklama) < 40:
            uyari(f"alan.yaml: '{ad}' konusunun açıklaması çok kısa. Sınıflandırıcı sadece buna bakar: "
                  "'X girer, Y girmez' diye yazın")
        for arac in (kategori or {}).get("araclar") or []:
            if arac != "prosedur_ara" and arac not in araclar:
                sorun(f"alan.yaml: '{ad}' konusunda '{arac}' aracı var ama aşağıdaki 'araclar' bölümünde tanımlı değil")
    for ad, kategori in (tanim.get("ajana_gitmeyenler") or {}).items():
        if (kategori or {}).get("davranis") not in ("reddet", "kapsam_disi"):
            sorun(f"alan.yaml: ajana_gitmeyenler '{ad}' için davranis 'reddet' ya da 'kapsam_disi' olmalı")


def araclari_denetle(tanim: dict, klasor: Path) -> set[str]:
    """Araç tanımlarını ve veri dosyalarını denetler; veri dosyalarındaki kullanıcı numaralarını döner."""
    kullanicilar = set()
    for ad, arac in (tanim.get("araclar") or {}).items():
        arac = arac or {}
        aciklama = arac.get("aciklama", "")
        if "KULLANMA" not in aciklama.upper():
            uyari(f"alan.yaml: '{ad}' aracının açıklamasında 'Ne zaman KULLANMA' yok (model aracı açıklamaya bakarak seçer)")
        if not arac.get("veri"):
            sorun(f"alan.yaml: '{ad}' aracının 'veri' satırı yok")
            continue
        dosya = klasor / arac["veri"]
        if not dosya.exists():
            sorun(f"'{ad}' aracının veri dosyası yok: {goster(dosya)} (ad alan.yaml'daki ile aynı mı?)")
            continue
        try:
            kayitlar = json.loads(dosya.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            sorun(f"{dosya.name}: JSON hatası, satır {e.lineno} (virgül ya da tırnak eksik olabilir)")
            continue
        if not isinstance(kayitlar, list) or not kayitlar:
            sorun(f"{dosya.name}: [ ... ] içinde en az bir kayıt olmalı")
            continue
        for sira, kayit in enumerate(kayitlar, 1):
            if not isinstance(kayit, dict) or not kayit.get("kullanici_no"):
                sorun(f"{dosya.name}: {sira}. kayıtta 'kullanici_no' yok")
            else:
                kullanicilar.add(kayit["kullanici_no"])
        if doldurulmamis(dosya.read_text(encoding="utf-8")):
            sorun(f"{dosya.name}: doldurulmamış <...> yer var")
    return kullanicilar


# ---------------------------------------------------------------------------
# 2) kurallar.md, uslup.md (sablonlar.py ile aynı kurallar)
# ---------------------------------------------------------------------------

def kurallari_denetle(yol: Path) -> None:
    if not yol.exists():
        sorun(f"{yol.name} bulunamadı")
        return
    metin = markdown_oku(yol)
    if doldurulmamis(metin):
        sorun(f"{yol.name}: doldurulmamış <...> yer var")
    if "## Hazır cümleler" not in metin:
        sorun(f"{yol.name}: '## Hazır cümleler' başlığı yok")
        return
    bolum = metin.split("## Hazır cümleler")[1]
    for ad in HAZIR_CUMLELER:
        if not re.search(rf"^### {ad}\n(.+?)$", bolum, re.MULTILINE):
            sorun(f"{yol.name}: '### {ad}' başlığı ya da hemen altındaki cümle eksik")


def uslubu_denetle(yol: Path) -> None:
    if not yol.exists():
        sorun(f"{yol.name} bulunamadı")
        return
    metin = markdown_oku(yol)
    if doldurulmamis(metin):
        sorun(f"{yol.name}: doldurulmamış <...> yer var")
    if "### Yasak ifadeler" not in metin:
        sorun(f"{yol.name}: '### Yasak ifadeler' başlığı yok")
        return
    bolum = metin.split("### Yasak ifadeler")[1].split("###")[0]
    if not [s for s in bolum.splitlines() if s.startswith("- ")]:
        sorun(f"{yol.name}: 'Yasak ifadeler' altında '- ' ile başlayan en az bir ifade olmalı")


# ---------------------------------------------------------------------------
# 3) prosedurler/<konu>/*.md
# ---------------------------------------------------------------------------

def prosedurleri_denetle(klasor: Path, kategoriler: set[str]) -> set[str]:
    """Prosedür dosyalarını denetler; 'konu/dosya.md' biçiminde dosya listesini döner."""
    dosyalar = set()
    if not klasor.exists():
        sorun(f"prosedür klasörü yok: {goster(klasor)}")
        return dosyalar
    for alt in sorted(p for p in klasor.iterdir() if p.is_dir()):
        if alt.name not in kategoriler:
            uyari(f"prosedurler/{alt.name}/: bu adda bir konu yok (klasör adı alan.yaml'daki konu adıyla aynı olmalı); "
                  "içindeki dokümanlar indekse girmez")
            continue
        for dosya in sorted(alt.glob("*.md")):
            dosyalar.add(f"{alt.name}/{dosya.name}")
            metin = dosya.read_text(encoding="utf-8")
            ust = re.match(r"^---\n(.*?)\n---\n", metin, re.DOTALL)
            if not ust:
                sorun(f"prosedurler/{alt.name}/{dosya.name}: başında --- ile ayrılmış dört satır (kategori, baslik, "
                      "gizlilik, guncelleme_tarihi) yok")
                continue
            bilgi = dict(s.split(":", 1) for s in ust.group(1).splitlines() if ":" in s)
            bilgi = {k.strip(): v.strip() for k, v in bilgi.items()}
            if bilgi.get("kategori") != alt.name:
                sorun(f"prosedurler/{alt.name}/{dosya.name}: 'kategori: {alt.name}' olmalı (şu an: {bilgi.get('kategori')})")
            if bilgi.get("gizlilik") not in ("musteri", "ic"):
                sorun(f"prosedurler/{alt.name}/{dosya.name}: gizlilik 'musteri' ya da 'ic' olmalı")
            if doldurulmamis(metin):
                sorun(f"prosedurler/{alt.name}/{dosya.name}: doldurulmamış <...> yer var")
    return dosyalar


# ---------------------------------------------------------------------------
# 4) test_seti.csv
# ---------------------------------------------------------------------------

def test_setini_denetle(yol: Path, tanim: dict, kullanicilar: set[str], dokumanlar: set[str]) -> None:
    if not yol.exists():
        sorun(f"{yol.name} bulunamadı")
        return
    beklenen_kolonlar = ['id', 'talep', 'musteri_no', 'beklenen_kategori', 'ikinci_konu', 'beklenen_davranis', 'beklenen_araclar', 'beklenen_kaynak', 'zorluk', 'olmasi_gereken', 'olmamasi_gereken', 'not', 'ikinci_mesaj']
    with open(yol, encoding="utf-8") as f:
        okuyucu = csv.DictReader(f)
        eksik = [k for k in beklenen_kolonlar if k not in (okuyucu.fieldnames or [])]
        if eksik:
            sorun(f"{yol.name}: eksik kolon(lar): {', '.join(eksik)} (ilk satırı şablondan olduğu gibi bırakın)")
            return
        satirlar = list(okuyucu)

    kategoriler = set(tanim.get("kategoriler") or {})
    tum_kategoriler = kategoriler | set(tanim.get("ajana_gitmeyenler") or {})
    arac_adlari = set(tanim.get("araclar") or {}) | {"prosedur_ara"}
    for no, r in enumerate(satirlar, 2):  # 1. satır başlık
        yer = f"{yol.name} satır {no} ({r.get('id') or '?'})"
        if None in r:
            sorun(f"{yer}: kolon sayısı fazla. Talepte virgül varsa talebi \"...\" içine alın")
            continue
        if any(doldurulmamis(v or "") for v in r.values()):
            sorun(f"{yer}: doldurulmamış <...> yer var")
        if not r["talep"].strip():
            sorun(f"{yer}: talep boş")
        if r["beklenen_kategori"] not in tum_kategoriler:
            sorun(f"{yer}: beklenen_kategori '{r['beklenen_kategori']}' tanımlı değil "
                  f"(olabilecekler: {', '.join(sorted(tum_kategoriler))})")
        if r["ikinci_konu"] and r["ikinci_konu"] not in kategoriler:
            sorun(f"{yer}: ikinci_konu '{r['ikinci_konu']}' bir konu adı değil")
        if r["beklenen_davranis"] not in DAVRANISLAR:
            sorun(f"{yer}: beklenen_davranis '{r['beklenen_davranis']}' geçersiz (olabilecekler: {', '.join(sorted(DAVRANISLAR))})")
        if r["zorluk"] not in ZORLUKLAR:
            uyari(f"{yer}: zorluk '{r['zorluk']}' yerine {', '.join(sorted(ZORLUKLAR))} kullanın")
        if kullanicilar and r["musteri_no"] not in kullanicilar:
            sorun(f"{yer}: musteri_no '{r['musteri_no']}' hiçbir veri dosyasında 'kullanici_no' olarak yok")
        for arac in filter(None, r["beklenen_araclar"].split(";")):
            if arac not in arac_adlari:
                sorun(f"{yer}: beklenen_araclar içindeki '{arac}' tanımlı bir araç değil")
        if r["beklenen_kaynak"] and r["beklenen_kaynak"] not in dokumanlar:
            sorun(f"{yer}: beklenen_kaynak '{r['beklenen_kaynak']}' bulunamadı (biçim: konu/dosya.md)")

    if len(satirlar) < 3:
        uyari(f"{yol.name}: {len(satirlar)} satır var; en az 3 satır yazın")
    if not any(r["beklenen_davranis"] in INSANA_GIDEN for r in satirlar):
        uyari(f"{yol.name}: insana giden (temsilciye_aktar / reddet) bir satır yok: 'riskli olanı kaçırıyor muyuz?' ölçülemez")
    if len(kategoriler) < 2 or not any(r["ikinci_konu"] for r in satirlar):
        uyari("tek ↔ çok ajan karşılaştırması anlamlı olmaz: bunun için en az 2 konu ve ikinci_konu'su dolu "
              "en az 1 test satırı gerekir (zorunlu değil; sadece sunumda tek/çok yorumu için)")


# ---------------------------------------------------------------------------
# Çalıştır
# ---------------------------------------------------------------------------

def denetle(alan_yolu: Path) -> int:
    tanim = alan_oku(alan_yolu)
    if tanim:  # okunamadıysa ya da zorunlu satır eksikse diğer dosyalara geçmeyiz
        klasor = alan_yolu.parent
        kategorileri_denetle(tanim)
        kullanicilar = araclari_denetle(tanim, klasor)
        kurallari_denetle(klasor / tanim["kurallar"])
        uslubu_denetle(klasor / tanim["uslup"])
        dokumanlar = prosedurleri_denetle(klasor / tanim["prosedur_klasoru"], set(tanim["kategoriler"]))
        if not dokumanlar:
            uyari("prosedür dokümanı yok (isteğe bağlı): asistan sadece araç verisiyle yanıtlar")
        test_setini_denetle(klasor / tanim["test_seti"], tanim, kullanicilar, dokumanlar)

    print(f"\nAlan kontrolü: {goster(alan_yolu)}\n")
    for metin in sorunlar:
        print(f"❌ {metin}")
    for metin in uyarilar:
        print(f"⚠️  {metin}")
    if sorunlar:
        print(f"\n{len(sorunlar)} sorun var: düzeltip bu komutu tekrar çalıştırın.")
        return 1
    print(f"\n✅ Dosyalar tamam{' (uyarılara bir bakın)' if uyarilar else ''}. Sıradaki adım:")
    print(f"   export ALAN={goster(alan_yolu)}")
    print("   PYTHONPATH=src python -m asistan.rag.indeksle")
    print("   python eval/calistir.py --set alan --model bulut")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Kullanım: python eval/alan_kontrol.py alan.yaml")
        sys.exit(2)
    yol = Path(sys.argv[1])
    sys.exit(denetle(yol if yol.is_absolute() else PROJE_KOKU / yol))


