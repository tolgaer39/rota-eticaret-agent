from eval.evaluate import evaluate
from agent import ask
from store_db import connect, submit, decide, lookup


def test_cases():
    assert all(not row["Hatalar"] for row in evaluate())


def test_approval():
    db = connect(":memory:")
    assert "uygun" in submit(db, "M002", "S-10001", "İptal")
    for _ in range(2):
        submit(db, "M001", "S-10001", "İptal")
    assert db.execute("select count(*) from requests").fetchone()[0] == 1
    assert lookup(db, "M001", "S-10001")["status"] == "Hazırlanıyor"
    decide(db, 1, True)
    decide(db, 1, False)
    assert lookup(db, "M001", "S-10001")["status"] == "İptal edildi"


def test_memory_and_error():
    db = connect(":memory:")
    first = ask(db, "S-10003 nerede")
    assert ask(db, "İade istiyorum", memory=first["no"])["action"] == "İade"
    db.close()
    assert ask(db, "stok")["behavior"] == "temsilciye_aktar"


def test_recheck():
    db = connect(":memory:")
    submit(db, "M001", "S-10001", "İptal")
    with db:
        db.execute("update orders set status='Kargoda'")
    decide(db, 1, True)
    assert db.execute("select state from requests").fetchone()[0] == "Geçersiz"


def test_policy_after_order():
    db = connect(":memory:")
    r = ask(db, "İade süresi kaç gün?", memory="S-10003")
    assert r["action"] is None and r["tools"] == ["prosedur_ara"]
    assert ask(db, "S-10004 nerede", memory="S-10001")["no"] is None

