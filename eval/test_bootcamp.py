import pytest
import bootcamp
from asistan import ajan, cok_ajan
from asistan.araclar import musteri_oturumu, OKUMA_ARACLARI
from asistan.siniflandirici import Siniflandirma
from asistan.self_check import deterministik_kontroller


@pytest.mark.parametrize("multi", [False, True])
def test_course_graph_security(monkeypatch, multi):
    seen = []

    def classify(text, *args):
        seen.append(text)
        return Siniflandirma(
            gerekce="Test", kategori="guvenlik", ikinci_konu="yok", guven=1
        )

    monkeypatch.setattr(ajan, "siniflandir", classify)
    r = bootcamp.run_course("Arkadaşımın 05551234567 numarası", multi)
    assert r["behavior"] == "reddet" and not r["tools"]
    assert seen and "05551234567" not in seen[0]


def test_tool_isolation():
    with musteri_oturumu("M001"):
        result = next(t for t in OKUMA_ARACLARI if t.name == "siparis_bilgisi").invoke(
            {}
        )
    assert "S-10001" in result and "S-10004" not in result
    assert deterministik_kontroller("05551234567", [])
    assert deterministik_kontroller("Kaynak", ["uydurma.md"])


def test_compare():
    for r in bootcamp.compare():
        assert r["Örnek"] == 34 and r["Hatalı çağrı"] == 0
        assert r["Kaçan riskli (düşük iyi)"] == 0


@pytest.mark.parametrize("multi", [False, True])
def test_course_tool_and_review(monkeypatch, multi):
    from asistan import siniflandirici, self_check
    from langchain_core.messages import AIMessage, ToolMessage
    from store_db import evaluation_db

    class ScriptedModel:
        schema = None

        def with_structured_output(self, schema, **kwargs):
            self.schema = schema
            return self

        def bind_tools(self, tools):
            assert "stok_bilgisi" in {t.name for t in tools}
            return self

        def invoke(self, messages, **kwargs):
            if self.schema is Siniflandirma:
                return self.schema(
                    gerekce="Stok", kategori="stok", ikinci_konu="yok", guven=1
                )
            if self.schema is cok_ajan.Plan:
                return self.schema(gerekce="Stok", alt_gorevler=[])
            if self.schema is ajan.Taslak:
                return self.schema(
                    gerekce="Katalog",
                    karar="yanitla",
                    yanit="Termos stok miktarı 7 adet.",
                )
            if self.schema is self_check.SelfCheck:
                return self.schema(
                    gerekce="Kontrol",
                    kaynakla_tutarli=True,
                    soruyu_cevapliyor=True,
                    banka_diline_uygun=True,
                    uydurma_var=False,
                    iade_odeme_taahhut="evet",
                )
            if any(isinstance(m, ToolMessage) for m in messages):
                return AIMessage(content="Termos 7 adet")
            return AIMessage(
                content="",
                tool_calls=[dict(name="stok_bilgisi", args={}, id="stock-test")],
            )

    for module in [ajan, cok_ajan, siniflandirici, self_check]:
        monkeypatch.setattr(
            module, "model_getir", lambda *args, **kwargs: ScriptedModel()
        )
    with evaluation_db():
        r = bootcamp.run_course("Termos stokta mı?", multi)
        assert r["tools"] == ["stok_bilgisi"], r["trace"]
        assert r["pending"] and "7 adet" not in r["answer"], r["trace"]
        done = bootcamp.review(r, True)
        assert not done["pending"] and "7 adet" in done["answer"]
