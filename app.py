import streamlit as st
import os
import pandas as pd
from datetime import date
from bootcamp import availability, run_course, safe_demo, review, compare, maskele
from store_db import connect, submit, decide
from eval.evaluate import evaluate

from asistan.ayarlar import groq_session, model_getir

st.set_page_config(page_title="Rota | Operasyon", page_icon="◈", layout="wide")
st.markdown(
    """<style>
.stApp {background:#f6f8fc;color:#182945}
header[data-testid=stHeader]{background:transparent}
[data-testid=stSidebar]{background:#102544}
[data-testid=stSidebar] :is(p,h1,h2,h3,small,label){color:#eaf3ff!important}
[data-testid=stSidebar] [data-testid=stRadio] label{padding:7px 0}
.block-container{padding-top:3.5rem;max-width:1260px}
[data-testid=stMetric], [data-testid=stVerticalBlockBorderWrapper]{background:white;border-radius:16px}
[data-testid=stMetric]{padding:18px;border:1px solid #dce5f0}
[data-testid=stMetricValue]{font-weight:700;color:#145d68}
h1,h2,h3{letter-spacing:-.035em}
</style>""",
    unsafe_allow_html=True,
)
db = connect()
ss = st.session_state
ss.setdefault("history", [])
ss.setdefault("memory", None)
with st.sidebar:
    st.title("◈  Rota")
    st.caption("E-TİCARET   /   OPERASYON")
    page = st.radio(
        "Çalışma alanı",
        [
            "Genel bakış",
            "AI Asistan",
            "Siparişler",
            "Ürünler ve stok",
            "Onay merkezi",
            "Agent izleme",
            "Performans",
        ],
        label_visibility="collapsed",
    )
    st.divider()
    multi = st.toggle("Çok ajan", value=True)
    engine = st.selectbox("Çalışma modu", ["Groq", "Kural", "Qwen"])
    provider = "groq" if engine == "Groq" else "yerel"
    ai = engine != "Kural"
    secret = ""
    reason = availability() if engine == "Qwen" else ""
    if engine == "Groq":
        st.caption(
            "Maskelenmiş talep, araç sonuçları ve ilgili belgeler Groq'a gönderilir. Yalnız sentetik veri kullanın."
        )
        if not os.getenv("GROQ_API_KEY"):
            secret = st.text_input("Groq API anahtarı", type="password").strip()
            st.link_button("Groq anahtarı oluştur", "https://console.groq.com/keys")
            if not secret:
                reason = "Groq anahtarını girin"
        if not reason and st.button("Groq bağlantısını doğrula"):
            try:
                from groq import Groq
                with Groq(api_key=secret or os.getenv("GROQ_API_KEY"),timeout=10,max_retries=0) as client:
                    available={m.id for m in client.models.list().data}
                choices=[os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b","llama-3.3-70b-versatile","openai/gpt-oss-20b","qwen/qwen3-32b","llama-3.1-8b-instant"]
                ss.groq_model=next((x for x in choices if x in available),"")
                if ss.groq_model:
                    with groq_session(secret,ss.groq_model):
                        model_getir("groq").invoke("Yalnız OK yaz")
                    st.success("Groq yanıt verdi.")
                else:
                    st.warning(", ".join(sorted(available)))
            except Exception as exc:
                st.error(f"Groq · {type(exc).__name__} · {getattr(exc,'code',None)}")
        if ss.get("groq_model"):
            st.caption("Model · "+ss.groq_model)
    live = ai and not reason
    vector = st.toggle("BGE-M3 arama", value=True, disabled=live)
    st.caption("Yerel demo · M001  /  Operatör")
    if reason:
        st.warning(reason + " · Kural moduna geçildi.")
    st.caption(
        "Eğitim ajanı · Yanıt onayı" if live else "Kural modu · Sipariş işlemleri"
    )
orders = pd.read_sql_query(
    "SELECT no AS Sipariş, product AS Ürün, status AS Durum, delivery AS Teslim FROM orders WHERE owner=?",
    db,
    params=("M001",),
)
stock = pd.read_sql_query("SELECT product AS Ürün, qty AS Adet FROM stock", db)
pending = db.execute("SELECT * FROM requests WHERE state='Bekliyor'").fetchall()
late = orders[(orders.Durum == "Kargoda") & (orders.Teslim < date.today().isoformat())]
st.caption("ROTA    /    M001    /    " + date.today().strftime("%d.%m.%Y"))
st.title(page)
if page == "Genel bakış":
    st.write("Bugün hangi siparişler müdahale bekliyor?")
    for col, title, value in zip(
        st.columns(4),
        ["Sipariş", "Geciken kargo", "Onay bekleyen", "Stokta yok"],
        [len(orders), len(late), len(pending), sum(stock.Adet == 0)],
    ):
        col.metric(title, value)
    st.write("")
    left, right = st.columns([3, 2])
    with left, st.container(border=True):
        st.subheader("Geciken gönderiler")
        st.caption("Tahmini teslim tarihini aşan kargolar")
        st.dataframe(late, hide_index=True, width="stretch")
        st.info("AI Asistan’da bir sipariş numarasıyla inceleme başlatabilirsiniz.")
    with right, st.container(border=True):
        st.subheader("Sipariş dağılımı")
        for status, n in orders.Durum.value_counts().items():
            st.write(f"{status}  ·  **{n}**")
            st.progress(int(n) / len(orders))
elif page == "AI Asistan":
    st.caption("Müşteri oturumu · M001   /   Başvurular yalnızca düğmeyle iletilir.")
    question = st.chat_input("Sipariş, iade veya stok hakkında sorun", max_chars=600)
    for col, example in zip(
        st.columns(3),
        [
            "S-10002 gecikti, iptal edebilir miyim?",
            "S-10003 iade istiyorum",
            "Kulaklık stokta mı?",
        ],
    ):
        if col.button(example, width="stretch"):
            question = example
    if st.button("Sohbeti temizle"):
        if any(r.get("pending") for _, r in ss.history):
            st.warning("Önce Onay merkezindeki yanıt taslaklarını karara bağlayın.")
            st.stop()
        ss.history = []
        ss.memory = None
    if question:
        with st.spinner("Kayıtlar ve prosedürler kontrol ediliyor…"):
            if live:
                last = ss.history[-1][1] if ss.history else {}
                thread = (
                    last.get("thread")
                    if last.get("behavior") == "netlestir"
                    and last.get("provider") == provider
                    and last.get("mode") == ("cok" if multi else "tek")
                    else None
                )
                try:
                    with groq_session(secret,ss.get("groq_model","")):
                        result = run_course(question, multi, thread, provider)
                except Exception as exc:
                    st.error(
                        f"Eğitim ajanı durdu ({type(exc).__name__}). İşlem yapılmadı."
                    )
                    st.stop()
            else:
                result = safe_demo(
                    db, question, memory=ss.memory, multi=multi, vector=vector
                )
        ss.memory = result["no"]
        ss.history.append((maskele(question), result))
    for i, (q, r) in enumerate(ss.history):
        st.chat_message("user").text(q)
        with st.chat_message("assistant"):
            st.write(r["answer"])
            if r["sources"]:
                st.caption("Kaynak · " + "  /  ".join(r["sources"]))
            st.caption(" → ".join(r["trace"]) + f" · {r['ms']} ms")
            if r["action"] and i == len(ss.history) - 1:
                if st.button(
                    f"{r['no']} · {r['action']} talebini gönder",
                    key=str(i),
                    type="primary",
                ):
                    r["notice"] = submit(db, "M001", r["no"], r["action"])
                    r["action"] = None
                    st.rerun()
            if r.get("notice"):
                st.info(r["notice"])
elif page == "Siparişler":
    selected = st.multiselect("Durum", orders.Durum.unique())
    st.dataframe(
        orders[orders.Durum.isin(selected)] if selected else orders,
        hide_index=True,
        width="stretch",
    )
elif page == "Ürünler ve stok":
    st.bar_chart(stock, x="Ürün", y="Adet", color="#087e83")
    st.dataframe(stock, hide_index=True, width="stretch")
elif page == "Onay merkezi":
    st.caption("Operatör demo ekranı · Gerçek ödeme veya gönderim yapılmaz.")
    drafts = [(i, r) for i, (_, r) in enumerate(ss.history) if r.get("pending")]
    for i, r in drafts:
        st.subheader("Yanıt taslağı")
        st.text(r["draft"])
        for col, label, ok in [
            (st.container(), "Yanıtı onayla", True),
            (st.container(), "Yanıtı reddet", False),
        ]:
            if col.button(label, key=f"draft{i}{ok}"):
                ss.history[i] = (ss.history[i][0], review(r, ok))
                st.rerun()
    transfers = pd.read_sql_query(
        "SELECT id AS Talep, reason AS Neden FROM handoffs WHERE owner='M001'", db
    )
    if not transfers.empty:
        st.write("Temsilciye aktarılanlar")
        st.dataframe(transfers, hide_index=True)
    if not pending and not drafts:
        st.info("Bekleyen talep yok.")
    for row in pending:
        a, b, c = st.columns([3, 1, 1])
        a.write(f"#{row['id']} · {row['no']} · {row['action']}")
        for col, label, ok in [(b, "Onayla", True), (c, "Reddet", False)]:
            if col.button(label, key=label + str(row["id"])):
                decide(db, row["id"], ok)
                st.rerun()
    st.dataframe(
        pd.read_sql_query(
            "SELECT id AS Talep,no AS Sipariş,action AS İşlem,state AS Durum FROM requests ORDER BY id DESC",
            db,
        ),
        hide_index=True,
    )
elif page == "Agent izleme":
    if not ss.history:
        st.info("Önce AI Asistan ekranında bir soru sorun.")
    for _, r in reversed(ss.history):
        st.write(r["behavior"], r["ms"], "ms")
        if r.get("cost"):
            st.json(r["cost"])
        st.write(" → ".join(r["trace"]))
        st.caption("Araçlar · " + ", ".join(r["tools"]))
else:
    st.write(
        "Kural tabanlı test · Geçici veritabanı · Dil modeli ve vektör araması kapalı"
    )
    if st.button("Senaryoları çalıştır", type="primary"):
        ss.report = evaluate()
    if "report" in ss:
        st.dataframe(ss.report, hide_index=True)
    st.subheader("Hafta 5 değerlendirmesi")
    st.caption(
        "T25 · Termos stoku · 2 akış · Kota için arada 60 saniye beklenir"
        if live and provider == "groq"
        else "34 senaryo × 2 akış. Model açıkken testler uzun sürebilir."
    )
    if st.button(
        engine + " ile karşılaştır"
        if live
        else "Kuralları eğitim ölçütleriyle karşılaştır"
    ):
        with st.spinner("Değerlendirme sürüyor…"):
            with groq_session(secret,ss.get("groq_model","")):
                ss["course_" + str(live) + engine] = compare(live, provider)
    if "course_" + str(live) + engine in ss:
        st.dataframe(
            pd.DataFrame(ss["course_" + str(live) + engine]).set_index("Akış").T
        )
db.close()


