import json
import sqlite3
from pathlib import Path
from datetime import date, timedelta

import sys
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from asistan.alan import ALAN as AREA


from contextvars import ContextVar
from contextlib import contextmanager
from tempfile import TemporaryDirectory

_db_file = ContextVar("rota_db", default=ROOT / "rota.db")


@contextmanager
def evaluation_db():
    with TemporaryDirectory() as folder:
        token = _db_file.set(Path(folder) / "test.db")
        try:
            yield
        finally:
            _db_file.reset(token)


def connect(path=None):
    path = path or _db_file.get()
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS handoffs(id INTEGER PRIMARY KEY,owner TEXT,reason TEXT);
        CREATE TABLE IF NOT EXISTS orders(no TEXT PRIMARY KEY, owner TEXT, product TEXT, status TEXT, delivery TEXT);
        CREATE TABLE IF NOT EXISTS stock(product TEXT PRIMARY KEY, qty INTEGER);
        CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, no TEXT, action TEXT, state TEXT DEFAULT 'Bekliyor');
        CREATE UNIQUE INDEX IF NOT EXISTS active ON requests(no,action) WHERE state='Bekliyor';
    """)
    with db:
        for item in json.loads(AREA["araclar"]["siparis_bilgisi"]["veri"].read_text(encoding="utf8")):
            delivery = date.today() + timedelta(days=item.get("tahmini_teslime_kalan_gun", -item.get("teslimden_gecen_gun", 0)))
            db.execute(
                "INSERT OR IGNORE INTO orders VALUES(?,?,?,?,?)",
                (
                    item["no"],
                    item["kullanici_no"],
                    item["urun"],
                    item["durum"],
                    delivery.isoformat(),
                ),
            )
        for item in json.loads(AREA["araclar"]["stok_bilgisi"]["veri"].read_text(encoding="utf8")):
            db.execute(
                "INSERT OR IGNORE INTO stock VALUES(?,?)", (item["urun"], item["adet"])
            )
    return db


def lookup(db, owner, no):
    return db.execute(
        "SELECT * FROM orders WHERE owner=? AND no=?", (owner, no)
    ).fetchone()


def eligible(row, action):
    if not row:
        return False
    days = (date.today() - date.fromisoformat(row["delivery"])).days
    return {
        "İptal": row["status"] == "Hazırlanıyor",
        "İade": row["status"] == "Teslim edildi" and 0 <= days <= 14,
        "İnceleme": row["status"] == "Kargoda" and days > 0,
    }.get(action, False)


def submit(db, owner, no, action):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not eligible(lookup(db, owner, no), action):
            return "Talep artık uygun değil."
        cur = db.execute(
            "INSERT OR IGNORE INTO requests(no,action) VALUES(?,?)", (no, action)
        )
        return "Onay kuyruğuna eklendi." if cur.rowcount else "Zaten onay bekliyor."


def decide(db, key, approve):
    with db:
        db.execute("BEGIN IMMEDIATE")
        req = db.execute(
            "SELECT * FROM requests WHERE id=? AND state='Bekliyor'", (key,)
        ).fetchone()
        if not req:
            return
        state = "Reddedildi"
        if approve:
            row = db.execute("SELECT * FROM orders WHERE no=?", (req["no"],)).fetchone()
            state = "Geçersiz"
            if eligible(row, req["action"]):
                state = "Onaylandı"
                status = {"İade": "İade başlatıldı", "İptal": "İptal edildi"}.get(
                    req["action"]
                )
                if status:
                    db.execute(
                        "UPDATE orders SET status=? WHERE no=?", (status, req["no"])
                    )
                else:
                    state = "İncelemede"
        db.execute("UPDATE requests SET state=? WHERE id=?", (state, key))
