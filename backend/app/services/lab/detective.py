# -*- coding: utf-8 -*-
"""Data detective service: grounded RAG over the platform's own facts.

A Chinese fact base is derived deterministically from the silver panel
(latest indicator values, age-structure milestones, contraction signals,
extremes, long-horizon changes), embedded with DashScope text-embedding-v3
and indexed in a persistent local ChromaDB store. When embeddings are
unavailable (no key / offline), retrieval degrades to a local Chinese
bigram keyword scorer, so answer grounding never silently breaks.

Hard output rules (enforced both in the prompt and by a response guard):
* only population/economy questions are answered;
* answers must be grounded in the retrieved facts, never fabricated;
* no file names, paths, URLs, .html/.py/.js tokens, or directory names;
* pages are named only by their Chinese display names and the user is
  sent "从主页（总控中心）点击对应功能卡片进入".
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request
from datetime import datetime

from app.config import (AI_API_KEY, AI_BASE_URL, AI_CHAT_MODEL,
                        AI_REQUEST_TIMEOUT, AI_TEMPERATURE)
from app.routers.ai_agent import _call_dashscope_sync
from app.utils.exceptions import AuthException

from . import age, anomaly, common

logger = logging.getLogger(__name__)

DETECTIVE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))), "data", "lab_detective")
STATE_FILE = os.path.join(DETECTIVE_DIR, "state.json")
FACTS_FILE = os.path.join(DETECTIVE_DIR, "facts.json")
CHROMA_DIR = os.path.join(DETECTIVE_DIR, "chroma")
COLLECTION_NAME = "lab_facts"

EMBED_MODEL = "text-embedding-v3"
EMBED_BATCH = 10
TOP_K = 6
MAX_QUESTION = 200

OFFLINE_NOTE = "数据侦探当前以本地事实库工作（语义检索不可用），换个更具体的问法（省名+指标+年份）会更准。"

DISCLAIMER = ("数据侦探的回答由 AI 基于实验室已核实的省级人口与经济数据卡片生成，"
              "仅供研究参考；当已核实数据未覆盖您的问题时会如实说明，不进行推测。"
              "人口与经济数据口径以国家统计局公布为准。")

SCOPE_NOTE = ("侦探只回答中国省级人口、年龄结构、老龄化、人口收缩与经济指标问题，"
              "所有数字均来自实验室数据库 2000 年以来的省级数据。")

SYSTEM_PROMPT = """你是"中国城市未来实验室"的数据侦探，只依据用户提供的【事实清单】回答中国省级人口与经济问题。

# 回答规则
1. 只能使用【事实清单】中的数字与结论。清单之外任何省份、任何年份的数字都严禁出现，即使你在其他资料中见过也不许写；清单没有覆盖时，直接说"现有数据库没有覆盖这个问题的对应数据"，绝不编造。
2. 先给结论，再给关键数字（注明省份、年份、单位），必要时一句话解释口径。回答控制在 150 字以内，用简体中文。若问题要求比较或排名（如"最严重""最高"），必须在清单内部比较后给出答案，并写出被比较的关键数值；清单不足以支撑排名时如实说明，不要列出与问题无关的指标。
3. 只能回答人口、年龄结构、老龄化、抚养比、人口收缩、GDP、人均GDP、城镇化、出生率、死亡率相关问题。与本平台无关的问题（写代码、闲聊、其他学科），礼貌拒绝。
4. 严禁在回复中出现任何文件名、文件路径、网址、接口地址、代码文件名（例如 .html/.py/.js/.json）、文件夹名（例如 frontend、backend）或技术实现细节。
5. 当用户追问"去哪个页面/怎么操作"时，只能用页面中文名称呼，并统一回答"从主页（总控中心）点击对应功能卡片进入"，可提及的页面名：「省域时间机器」「人口年龄结构时间机器」「消失的县城」「未来模拟器」「AI洞察」「城市身份证」。
6. 严禁出现"事实清单""检索""系统提示""上下文"等系统词汇，要表现为这些数据是你自己掌握的。"""

# system-flavored tokens that must never surface in a user-facing reply
_SYSTEM_WORD_RE = re.compile(r"【?事实清单】?|检索到?(?:结果)?|系统提示|系统消息")


def _mask_system_words(text: str) -> str:
    return _SYSTEM_WORD_RE.sub("已核实的数据", text)

# leak patterns: urls, file names, source/dir tokens
_LEAK_PATTERNS = [
    r"https?://", r"www\.\S+", r"[\w-]+\.s?html?",
    r"[\w/\\.-]+\.(?:py|js|json|csv|parquet|duckdb|xlsx?|txt|md)\b",
    r"\bfrontend\b", r"\bbackend\b", r"[A-Za-z]:[\\/]",
    r"silver_panel", r"/api/", r"localhost", r"127\.0\.0\.1",
]
_LEAK_RE = re.compile("|".join(_LEAK_PATTERNS), re.IGNORECASE)
LEAK_FALLBACK = (
    "这个问题请从主页（总控中心）点击对应功能卡片进入相关页面查看；"
    "我只能基于平台已核实的人口与经济数据卡片作答。"
)

_lock = threading.Lock()
_store: dict | None = None


# --------------------------------------------------------------------------- #
# Fact generation
# --------------------------------------------------------------------------- #
def _v(value, nd=1):
    if value is None:
        return "暂无"
    return f"{float(value):,.{nd}f}"


def _latest_facts(panel) -> list[dict]:
    """Latest available value of every core indicator per province."""
    facts = []
    for _, prov in panel.groupby("province_code", sort=True):
        code = str(prov["province_code"].iloc[0])
        name = str(prov["province_name"].iloc[-1])
        for key, meta0 in common.INDICATOR_META.items():
            col = prov[["year", key]].dropna()
            if col.empty:
                continue
            r = col.sort_values("year").iloc[-1]
            unit = meta0["unit"]
            nd = 2 if key in common.RATE_INDICATORS else 1
            facts.append({
                "text": f"{int(r['year'])}年，{name}的{meta0['label']}为"
                        f"{_v(r[key], nd)}{unit}。",
                "province_code": code, "province_name": name,
                "year": int(r["year"]), "indicator": key,
                "category": "level", "value": round(float(r[key]), 4),
                "unit": unit,
            })
    return facts


def _age_facts(panel) -> list[dict]:
    facts = []
    for code in sorted(panel["province_code"].unique()):
        try:
            d = age.age_series(str(code), panel=panel)
        except Exception as exc:
            # 单省数据异常不应影响事实库整体构建
            logger.debug("age_series failed for %s: %s", code, exc)
            continue
        if not d:
            continue
        latest = d["latest"]
        name = d["province_name"]
        if latest["share_65_plus"] is not None:
            facts.append({
                "text": f"{latest['year']}年，{name}65岁及以上人口占比为"
                        f"{latest['share_65_plus']:.1f}%，处于"
                        f"{latest['aging_stage_label']}阶段；"
                        f"0-14岁占比{latest['share_0_14']:.1f}%，"
                        f"老年人口抚养比{latest['dep_old']:.1f}%，"
                        f"总抚养比{latest['dep_total']:.1f}%。",
                "province_code": code, "province_name": name,
                "year": latest["year"], "indicator": "pop_age_65_plus",
                "category": "age", "value": latest["share_65_plus"],
                "unit": "%",
            })
        m = d["milestones"]
        if m["first_aged_year"]:
            facts.append({
                "text": f"{name}在{m['first_aged_year']}年进入老龄社会"
                        f"（65岁及以上人口占比达到14%）。",
                "province_code": code, "province_name": name,
                "year": m["first_aged_year"], "indicator": "pop_age_65_plus",
                "category": "age_milestone", "value": 14.0, "unit": "%"})
        if m["first_super_aged_year"]:
            facts.append({
                "text": f"{name}在{m['first_super_aged_year']}年进入超老龄社会"
                        f"（65岁及以上人口占比达到20%）。",
                "province_code": code, "province_name": name,
                "year": m["first_super_aged_year"],
                "indicator": "pop_age_65_plus",
                "category": "age_milestone", "value": 20.0, "unit": "%"})
    # cross-province extremes at the latest snapshot year
    yr = age.year_range(panel)["end_year"]
    snap = age.age_snapshot(yr, panel=panel)["provinces"]
    if snap:
        old = snap[0]
        young = snap[-1]
        facts.append({
            "text": f"{yr}年全国31个省级行政区中，65岁及以上人口占比最高的是"
                    f"{old['province_name']}，为{old['share_65_plus']:.1f}%；"
                    f"最低的是{young['province_name']}，"
                    f"为{young['share_65_plus']:.1f}%。",
            "province_code": "", "province_name": "全国", "year": yr,
            "indicator": "pop_age_65_plus", "category": "age_ranking",
            "value": old["share_65_plus"], "unit": "%"})
    return facts


def _contraction_facts(panel) -> list[dict]:
    facts = []
    rank = anomaly.contraction_ranking(panel=panel)
    yr = rank["provinces"][0]["year"] if rank["provinces"] else None
    facts.append({
        "text": f"{yr}年，全国31个省级行政区中有{rank['n_shrinking']}个"
                f"常住人口同比减少。",
        "province_code": "", "province_name": "全国", "year": yr,
        "indicator": "pop_total", "category": "contraction_overview",
        "value": float(rank["n_shrinking"]), "unit": "个"})
    for p in rank["provinces"][:10]:
        if p["status"] != "shrinking":
            continue
        facts.append({
            "text": f"{p['year']}年，{p['province_name']}常住人口同比减少"
                    f"{abs(p['yoy_pct']):.2f}%，已连续减少"
                    f"{p['decline_streak']}年，较历史峰值回撤"
                    f"{abs(p['drawdown_pct']):.1f}%。",
            "province_code": p["province_code"],
            "province_name": p["province_name"], "year": p["year"],
            "indicator": "pop_total", "category": "contraction",
            "value": p["yoy_pct"], "unit": "%"})
    nat = anomaly.national_aggregate(panel=panel)
    if nat.get("peak_year"):
        trend = (f"自{nat['streak_start']}年起转为减少，"
                 if nat.get("streak_start") else "目前仍在增长，")
        facts.append({
            "text": f"31个省级行政区合计常住人口在{nat['peak_year']}年达到峰值"
                    f"{nat['peak_value']:,.0f}万人，{trend}"
                    f"{nat['latest_year']}年合计{nat['latest_value']:,.0f}万人，"
                    f"最新同比{nat['latest_yoy_pct']:+.2f}%。",
            "province_code": "", "province_name": "全国",
            "year": nat["latest_year"], "indicator": "pop_total",
            "category": "national", "value": nat["latest_yoy_pct"], "unit": "%"})
    return facts


def _change_facts(panel) -> list[dict]:
    """Long-horizon changes for pop_total and gdp per province."""
    facts = []
    for key, label, unit in (("pop_total", "常住人口", "万人"),
                             ("gdp", "地区生产总值", "亿元")):
        for _, prov in panel.groupby("province_code", sort=True):
            code = str(prov["province_code"].iloc[0])
            name = str(prov["province_name"].iloc[-1])
            col = prov[["year", key]].dropna().sort_values("year")
            if len(col) < 6:
                continue
            first, last = col.iloc[0], col.iloc[-1]
            if first[key] == 0:
                continue
            chg = (last[key] - first[key]) / abs(first[key]) * 100.0
            facts.append({
                "text": f"{name}的{label}从{int(first['year'])}年的"
                        f"{first[key]:,.1f}{unit}变化到{int(last['year'])}年的"
                        f"{last[key]:,.1f}{unit}，累计变化{chg:+.1f}%。",
                "province_code": code, "province_name": name,
                "year": int(last["year"]), "indicator": key,
                "category": "change", "value": round(float(chg), 2),
                "unit": "%"})
    return facts


def _extreme_facts(panel) -> list[dict]:
    facts = []
    specs = [
        ("gdp", "地区生产总值总量", "亿元", False),
        ("gdp_per_capita", "人均地区生产总值", "元", False),
        ("pop_total", "常住人口规模", "万人", False),
        ("urban_rate", "城镇化率", "%", False),
        ("birth_rate", "人口出生率", "‰", False),
        ("death_rate", "人口死亡率", "‰", True),   # low is notable
    ]
    for key, label, unit, low_notable in specs:
        if key not in panel.columns:
            continue
        col = panel[["province_name", "year", key]].dropna()
        if col.empty:
            continue
        yr = int(col["year"].max())
        cross = col[col["year"] == yr]
        if len(cross) < 3:
            continue
        top = cross.loc[cross[key].idxmax()]
        facts.append({
            "text": f"{yr}年，{label}最高的省级行政区是{top['province_name']}，"
                    f"为{top[key]:,.1f}{unit}。",
            "province_code": "", "province_name": str(top["province_name"]),
            "year": yr, "indicator": key, "category": "extreme",
            "value": round(float(top[key]), 2), "unit": unit})
        if low_notable:
            low = cross.loc[cross[key].idxmin()]
            facts.append({
                "text": f"{yr}年，{label}最低的省级行政区是{low['province_name']}，"
                        f"为{low[key]:,.1f}{unit}。",
                "province_code": "", "province_name": str(low["province_name"]),
                "year": yr, "indicator": key, "category": "extreme",
                "value": round(float(low[key]), 2), "unit": unit})
    return facts


def build_facts(panel=None) -> list[dict]:
    """All grounded facts derived from the current panel."""
    panel = panel if panel is not None else common.get_panel()
    facts = (_latest_facts(panel) + _age_facts(panel)
             + _contraction_facts(panel) + _change_facts(panel)
             + _extreme_facts(panel))
    for i, f in enumerate(facts):
        f["id"] = f"fact_{i:04d}"
    return facts


def facts_version(facts: list[dict]) -> str:
    h = hashlib.md5()
    for f in facts:
        h.update(f["text"].encode("utf-8"))
    return h.hexdigest()[:12]


# --------------------------------------------------------------------------- #
# Embeddings (DashScope compatible-mode) with local fallback
# --------------------------------------------------------------------------- #
def embed_texts(texts: list[str]) -> list[list[float]]:
    if not AI_API_KEY:
        raise RuntimeError("AI_API_KEY not configured")
    url = AI_BASE_URL.rstrip("/") + "/embeddings"
    out: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        payload = {"model": EMBED_MODEL, "input": texts[i:i + EMBED_BATCH]}
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {AI_API_KEY}"}, method="POST")
        with urllib.request.urlopen(req, timeout=AI_REQUEST_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        vecs = {d["index"]: d["embedding"] for d in data["data"]}
        out.extend(vecs[j] for j in range(len(payload["input"])))
    return out


def _keyword_index(texts: list[str]) -> list[set[str]]:
    def toks(s: str) -> set[str]:
        s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9.%]+", " ", s)
        t = set()
        for w in s.split():
            t.add(w.lower())
        zh = re.findall(r"[\u4e00-\u9fff]", s)
        t.update(zh)
        t.update(zh[i] + zh[i + 1] for i in range(len(zh) - 1))
        t.update(re.findall(r"\d{4}", s))       # years
        return t
    return [toks(t) for t in texts]


def _keyword_search(query: str, facts: list[dict], k: int) -> list[dict]:
    q = _keyword_index([query])[0]
    if not q:
        return []
    scored = []
    for i, f in enumerate(facts):
        toks = _keyword_index([f["text"]])[0]
        hit = q & toks
        if not hit:
            continue
        score = sum(2.0 if len(t) >= 2 else 1.0 for t in hit)
        # province-name exact mention bonus
        if f.get("province_name") and f["province_name"] in query:
            score += 5.0
        scored.append((score, i))
    scored.sort(reverse=True)
    return [facts[i] for _, i in scored[:k]]


# --------------------------------------------------------------------------- #
# Store lifecycle (persistent chroma when embeddings work, JSON fallback)
# --------------------------------------------------------------------------- #
def _build_store_locked() -> dict:
    import chromadb

    facts = build_facts()
    version = facts_version(facts)
    os.makedirs(DETECTIVE_DIR, exist_ok=True)
    with open(FACTS_FILE, "w", encoding="utf-8") as fp:
        json.dump(facts, fp, ensure_ascii=False)

    mode, collection = "keyword", None
    try:
        embeddings = embed_texts([f["text"] for f in facts])
        client = chromadb.PersistentClient(path=CHROMA_DIR)
        try:
            client.delete_collection(COLLECTION_NAME)
        except Exception:
            # 集合尚不存在时删除会失败，属预期情况
            pass
        collection = client.create_collection(
            COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
        collection.add(
            ids=[f["id"] for f in facts],
            documents=[f["text"] for f in facts],
            embeddings=embeddings,
            metadatas=[{"province": f.get("province_name", ""),
                        "year": int(f["year"]) if f.get("year") else 0,
                        "category": f.get("category", "")} for f in facts])
        mode = "vector"
    except Exception as exc:
        logger.warning("detective embeddings unavailable, keyword mode: %s",
                       exc)
        mode = "keyword"

    state = {"version": version, "n_facts": len(facts), "mode": mode,
             "model": EMBED_MODEL if mode == "vector" else None,
             "built_at": datetime.now().isoformat(timespec="seconds")}
    with open(STATE_FILE, "w", encoding="utf-8") as fp:
        json.dump(state, fp, ensure_ascii=False, indent=2)
    return {"facts": facts, "state": state, "collection": collection}


def _get_store(force: bool = False) -> dict:
    global _store
    if not force and _store is not None:
        return _store
    with _lock:
        if not force and _store is not None:
            return _store
        _store = _build_store_locked()
        return _store


def store_status(force: bool = False) -> dict:
    st = _get_store(force)["state"]
    return {**st, "ai_configured": bool(AI_API_KEY),
            "ai_model": AI_CHAT_MODEL,
            "disclaimer": DISCLAIMER,
            "scope_note": SCOPE_NOTE,
            "offline_note": OFFLINE_NOTE,
            "suggestions": [
                "2025年哪个省人口收缩最严重？给出具体数字",
                "全国人口什么时候开始负增长？峰值是多少",
                "哪个省老龄化程度最高？到什么阶段了",
                "广东现在的人均GDP和城镇化率是多少",
            ]}


def _vector_search(question: str, facts: list[dict], k: int) -> list[dict]:
    """Vector recall with light query-aware category reranking.

    Embeddings cluster the right topic but do not know that '收缩最厉害'
    asks for a ranked winner, so we recall a wider candidate pool and
    boost categories matching the question's intent words.
    """
    collection = _get_store().get("collection")
    if collection is None:
        return []
    qv = embed_texts([question])
    pool = max(k * 2, 12)
    res = collection.query(query_embeddings=qv, n_results=pool)
    ids, dists = res["ids"][0], res["distances"][0]
    by_id = {f["id"]: f for f in facts}
    boost = 0.0
    if re.search(r"收缩|减少|下降|流失|负增长|降低", question):
        boost = 0.08
    ranked = []
    for fid, dist in zip(ids, dists):
        f = by_id.get(fid)
        if f is None:
            continue
        score = 1.0 - dist
        cat = f.get("category", "")
        if boost and cat in ("contraction", "contraction_overview", "national"):
            score += boost
        if re.search(r"老龄|老龄化|年龄|抚养比|65", question) and cat in (
                "age", "age_milestone", "age_ranking"):
            score += boost
        if re.search(r"最高|最大|最多|排名|最厉害|最严重|第一", question) and cat in (
                "extreme", "age_ranking", "contraction", "contraction_overview"):
            score += boost
        ranked.append((score, f))
    ranked.sort(key=lambda x: -x[0])
    return [f for _, f in ranked[:k]]


def search(question: str, k: int = TOP_K, force: bool = False) -> list[dict]:
    store = _get_store(force)
    facts = store["facts"]
    if store["state"]["mode"] == "vector" and store.get("collection"):
        try:
            return _vector_search(question, facts, k)
        except Exception as exc:
            logger.warning("vector retrieval failed, keyword fallback: %s", exc)
    return _keyword_search(question, facts, k)


# --------------------------------------------------------------------------- #
# Answer assembly + safety guard
# --------------------------------------------------------------------------- #
def sanitize_question(q: str) -> str:
    q = (q or "").strip()
    return q[:MAX_QUESTION]


def guard_answer(text: str) -> str:
    """Hide system vocabulary, then replace replies that leak files/URLs."""
    if not text:
        return LEAK_FALLBACK
    text = _mask_system_words(text)
    if _LEAK_RE.search(text):
        return LEAK_FALLBACK
    return text.strip()


def answer(question: str) -> dict:
    """Retrieve facts, call the LLM, guard the reply. Raises AuthException
    when no chat backend is configured."""
    q = sanitize_question(question)
    if not q:
        raise ValueError("问题不能为空")
    if not AI_API_KEY:
        raise AuthException(msg="数据侦探的 AI 能力未配置 API Key", code=503)

    facts = search(q)
    if facts:
        fact_block = "\n".join(f"{i+1}. {f['text']}"
                               for i, f in enumerate(facts))
    else:
        fact_block = "（未检索到与问题相关的事实）"
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user",
         "content": f"【事实清单】\n{fact_block}\n\n【问题】{q}"},
    ]
    raw = _call_dashscope_sync(messages)
    reply = guard_answer(raw)
    return {
        "answer": reply,
        "model": AI_CHAT_MODEL,
        "mode": _get_store()["state"]["mode"],
        "facts": [{"text": f["text"], "province_name": f.get("province_name"),
                   "year": f.get("year"), "indicator": f.get("indicator"),
                   "category": f.get("category")} for f in facts],
    }
