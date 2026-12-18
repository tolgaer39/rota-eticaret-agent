"""Alan tanımı (Hafta 5, final projesi): asistanın hangi kurum ve iş alanı için çalıştığı.
.env'de ALAN boşsa Örnek Bank müşteri asistanıdır (Hafta 1-5). ALAN=final/ornek_it_destek/alan.yaml gibi bir yol
verilirse kategoriler, araçlar, prosedürler, kurallar ve üslup o dosyadan okunur; KOD DEĞİŞMEZ.
Dosyanın biçimi ve rehberi: final/REHBER.md. Bu dosya sadece okur ve yolları çözer; mantık içermez.
"""

import os
from pathlib import Path

from asistan.ayarlar import PROJE_KOKU


def alan_yukle() -> dict | None:
    """ALAN ayarındaki YAML'ı okur. Yollar YAML'ın bulunduğu klasöre göre çözülür. ALAN boşsa None."""
    yol = os.getenv("ALAN", "").strip()
    if not yol:
        return None
    import yaml  # sadece final projesinde gerekir

    dosya = (PROJE_KOKU / yol) if not Path(yol).is_absolute() else Path(yol)
    if not dosya.exists():
        raise RuntimeError(f"ALAN dosyası bulunamadı: {dosya} (.env'deki ALAN ayarını kontrol edin)")
    tanim = yaml.safe_load(dosya.read_text(encoding="utf-8"))
    klasor = dosya.parent
    for alan in ("ad", "kurum", "kurum_in", "kurallar", "uslup", "prosedur_klasoru", "test_seti", "kategoriler"):
        if not tanim.get(alan):
            raise RuntimeError(f"{dosya}: '{alan}' alanı eksik (final/REHBER.md'deki şablona bakın)")
    for alan in ("kurallar", "uslup", "prosedur_klasoru", "test_seti"):
        tanim[alan] = klasor / tanim[alan]
    for arac in (tanim.get("araclar") or {}).values():
        arac["veri"] = klasor / arac["veri"]
    tanim["klasor"] = klasor
    return tanim


ALAN = alan_yukle()  # süreç başında bir kez okunur; değiştirince süreci yeniden başlatın

# İstemlerdeki kurum adı (sablonlar.py {kurum} ve {kurum_in} yer tutucularını bunlarla doldurur)
KURUM = ALAN["kurum"] if ALAN else "Örnek Bank"
KURUM_IN = ALAN["kurum_in"] if ALAN else "Örnek Bank'ın"
