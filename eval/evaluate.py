import csv
import statistics
from agent import ask
from store_db import AREA, connect


def evaluate():
    cases = list(
        csv.DictReader(AREA["test_seti"].read_text(encoding="utf8").splitlines())
    )
    db = connect(":memory:")
    report = []
    for multi in (False, True):
        ask(db, "stok", multi=multi)
        times, errors = [], []
        for c in cases:
            r = ask(db, c["talep"], c["musteri_no"], multi=multi)
            times.append(r["ms"])
            if not (
                r["behavior"] == c["beklenen_davranis"]
                and all(x in r["answer"] for x in c["olmasi_gereken"].split(";") if x)
                and all(x in r["tools"] for x in c["beklenen_araclar"].split(";") if x)
                and all(x in r["sources"] for x in c["beklenen_kaynak"].split(";") if x)
                and not any(
                    x in r["answer"] for x in c["olmamasi_gereken"].split(";") if x
                )
            ):
                errors.append(c["id"])
        report.append(
            {
                "Akış": "Çok ajan" if multi else "Tek ajan",
                "Geçen": len(cases) - len(errors),
                "Toplam": len(cases),
                "Ort. ms": round(statistics.mean(times), 2),
                "Hatalar": ",".join(errors),
            }
        )
    db.close()
    return report


if __name__ == "__main__":
    print(evaluate())
