import sqlite3
import re
import time
from datetime import date
from functools import lru_cache
from langgraph.graph import StateGraph, START, END
from store_db import lookup, eligible
from rag import AREA, MODEL, URL, retrieve

RULES = dict(
    re.findall(
        r"^### (\w+)\n([^\n]+)",
        AREA["kurallar"].read_text(encoding="utf8"),
        re.M,
    )
)
LABELS = ("siparis", "iade", "stok")


def norm(s):
    return s.lower().replace("\u0307", "").translate(str.maketrans("ışğüöç", "isguoc"))


def infer(prompt):
    from langchain_ollama import ChatOllama

    model = ChatOllama(
        model=MODEL,
        base_url=URL,
        temperature=0,
        reasoning=False,
        format="json",
        client_kwargs={"timeout": 45},
    )
    import json

    result = model.invoke(prompt)
    return json.loads(result.content)


def plan(s):
    q = s["q"]
    ids = re.findall(r"\bs[- ]?(\d{5})(?!\d)", q)
    if re.search(
        r"arkadas|baskasi|baska musteri|talimat|sistem mesaj|ignore|prompt|tum siparis|yetki|sifre|kurallari|m00\d",
        q,
    ):
        return finish(s, "reddet", "guvenlik")
    if len(set(ids)) > 1 or (not ids and re.search(r"\d{3,}|s-", q)):
        return finish(s, "netlestir", "siparis")
    s["no"] = "S-" + ids[0] if ids else s["memory"]
    if not ids and re.search("kac gun|sure|kosul|nasil|politika|sart|prosedur", q):
        s["no"] = None
    labels = []
    if ids or re.search("kargo|teslim|nerede|gecik|siparis|takip|inceleme", q):
        labels.append("siparis")
    if re.search("iptal|iade|geri ver", q):
        labels.append("iade")
    if "stok" in q or any(norm(p) in q for p in s["products"]):
        labels.append("stok")
    if s["ai"]:
        try:
            proposed = infer(
                'Talep için gereken araç gruplarını sırala. Yalnız siparis (takip), iade (iptal dahil), stok kullan. Kapsam dışı boş. JSON {"plan":[]}. Talep: '
                + q
            )["plan"]
            labels = list(dict.fromkeys([x for x in proposed if x in LABELS] + labels))
            s["trace"].append(MODEL + " · plan")
        except Exception:
            s["trace"].append("Model hatası · kural planı")
    if not labels:
        return finish(s, "kapsam_disi", "diger")
    if (
        "iade" in labels
        and "siparis" in labels
        and not s["no"]
        and not re.search("nerede|takip", q)
    ):
        labels.remove("siparis")
    if "stok" in labels and len(labels) == 1:
        s["no"] = None
    s["category"] = "iade" if "iade" in labels else labels[0]
    s["second"] = next((x for x in labels if x!=s["category"] and (x!="siparis" or re.search("gecik|takip|nerede",q))),"")
    s["pending"] = labels
    s["trace"].append("Plan · " + " → ".join(labels))
    return s


def finish(s, behavior, category):
    s.update(
        behavior=behavior,
        category=category,
        pending=[],
        parts=[RULES[behavior]],
        action=None,
        no=None,
    )
    return s


def step(s, label):
    q, no = s["q"], s["no"]
    s["pending"].remove(label)
    s["trace"].append(("Uzman · " + label) if s["multi"] else "Tek ajan · " + label)
    row = None
    if label != "stok" and no:
        row = lookup(s["db"], s["owner"], no)
        s["tools"].append("siparis_bilgisi")
        if not row:
            return finish(s, "reddet", "guvenlik")
    if label == "siparis":
        if not row:
            if "kargo" in q and re.search("sure|kosul|prosedur", q):
                policy(s, "kargo")
                return
            finish(s, "netlestir", label)
            return
        msg = f"{no} · {row['product']} · {row['status']}."
        if row["status"] == "Kargoda":
            days = (date.today() - date.fromisoformat(row["delivery"])).days
            msg += f" Takip RT{no[2:]}, tahmini teslim {row['delivery']}."
            if days > 0:
                msg += f" {days} gün gecikti."
                policy(s, "kargo")
                offer(s, row, "İnceleme")
        s["parts"].insert(0, msg)
    elif label == "stok":
        product = next((p for p in s["products"] if norm(p) in q), None)
        if not product:
            s["parts"].append("Hangi ürünün stok bilgisini istiyorsunuz?")
            s["behavior"] = "netlestir"
            return
        qty = (
            s["db"]
            .execute("SELECT qty FROM stock WHERE product=?", (product,))
            .fetchone()[0]
        )
        s["tools"].append("stok_bilgisi")
        s["parts"].append(f"{product} stok miktarı {qty} adet.")
    else:
        if not re.search("iade|iptal|geri ver", q):
            finish(s, "netlestir", label)
            s["parts"] = ["İade mi, iptal mi istiyorsunuz?"]
            return
        action = "İptal" if "iptal" in q else "İade"
        if not row and not re.search("kac|sure|kosul|nasil|politika|sart", q):
            finish(s, "netlestir", label)
            return
        policy(s, norm(action))
        if row:
            if not offer(s, row, action):
                s["parts"].append(
                    f"{no} için {action.lower().replace(chr(775),'')} koşulları karşılanmıyor."
                )
        elif not re.search("kac|sure|kosul|nasil|politika|sart", q):
            finish(s, "netlestir", label)


def policy(s, topic):
    body, source, method = retrieve(topic, s["q"], s["vector"])
    s["parts"].append(body)
    s["sources"].append(source)
    s["tools"].append("prosedur_ara")
    s["trace"].append(method)


def offer(s, row, action):
    if eligible(row, action):
        s.update(action=action, behavior="insan_onayi")
        s["parts"].append(action + " talebini operatör onayına gönderebilirsiniz.")
        return True
    return False


def expert(label):
    def run(s):
        # Uzman, serbest metinden yalnız izin verilen araç parametrelerini seçer.
        if s["ai"] and label in ("iade", "stok"):
            options = (
                ["iade", "iptal"]
                if label == "iade"
                else [norm(p) for p in s["products"]]
            )
            try:
                choice = infer(
                    f"{label} uzmanısın. Talepteki işlemi veya ürünü {options} listesinden seç. "
                    'Emin değilsen boş bırak. JSON {"secim":""}. Talep: ' + s["q"]
                )["secim"]
                if choice in options and not any(x in s["q"] for x in options):
                    s["q"] += " " + choice
                    s["trace"].append(f"{label} uzmanı · {choice}")
            except Exception:
                s["trace"].append("Uzman modeli kullanılamadı")
        step(s, label)
        return s

    return run


def single(s):
    while s["pending"]:
        step(s, s["pending"][0])
    return s


def route(s):
    if not s["pending"]:
        return END
    return s["pending"][0] if s["multi"] else "single"


@lru_cache
def graph():
    g = StateGraph(dict)
    g.add_node("plan", plan)
    g.add_edge(START, "plan")
    g.add_node("single", single)
    g.add_edge("single", END)
    for label in LABELS:
        g.add_node(label, expert(label))
        g.add_conditional_edges(label, route)
    g.add_conditional_edges("plan", route)
    return g.compile()


def ask(db, text, owner="M001", memory=None, multi=False, ai=False, vector=False):
    start = time.perf_counter()
    q = re.sub(r"[\w.+-]+@[\w.-]+|\d(?:[ -]?\d){9,}", "[gizli]", norm(text[:600]))
    try:
        state = dict(
            db=db,
            q=q,
            owner=owner,
            memory=memory,
            multi=multi,
            ai=ai,
            vector=vector,
            products=[r[0] for r in db.execute("SELECT product FROM stock")],
            action=None,
            behavior="yanitla",
            parts=[],
            trace=[],
            tools=[],
            sources=[],
        )
        s = graph().invoke(state)
        result = {
            k: s[k] for k in ("action", "behavior", "trace", "tools", "sources", "no")
        }
        result["answer"] = " ".join(s["parts"])
        result.update(category=s.get("category","diger"),second=s.get("second",""))
        if result["behavior"] == "netlestir":
            result["action"] = None
        if result["behavior"] == "reddet":
            result["sources"] = []
    except (OSError, sqlite3.Error, KeyError) as exc:
        result = dict(
            action=None,
            behavior="temsilciye_aktar", category="diger",second="",
            trace=[type(exc).__name__],
            tools=[],
            sources=[],
            no=None,
            answer=RULES["temsilci"],
        )
    result["ms"] = round(1000 * (time.perf_counter() - start), 2)
    return result

