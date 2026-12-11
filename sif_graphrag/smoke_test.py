"""LLM·BGE-M3·Docker 없이 sif_rag.py의 배관을 점검한다 — 진짜 Neo4j(5.26)에 적재하고 진짜 Cypher를 돌린다.
임베더와 LLM만 가짜다. 쓰는 법: NEO4J_URI(기본 bolt://127.0.0.1:7687), 인증 없는 서버면 NEO4J_PASSWORD 비워 둔다.
"""
import os
import sys
from pathlib import Path

import numpy as np
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from neo4j import GraphDatabase

sys.path.insert(0, str(Path(__file__).parent))
import sif_rag as S

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("✅" if cond else "❌"), name, detail)


pw = os.environ.get("NEO4J_PASSWORD")
driver = GraphDatabase.driver(os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"), auth=("neo4j", pw) if pw else None)
driver.verify_connectivity()

# ── 가짜 부품 ──
SCRIPT = {}          # 질문 → Cypher 답 목록(앞에서부터 하나씩)
calls = {"llm": 0}


def fake_llm_fn(pv):
    calls["llm"] += 1
    msgs = pv.to_messages()
    system, human = msgs[0].content, msgs[1].content
    if "Cypher 읽기 쿼리로 옮기는" in system:
        q = human.split("\n\n[반려된")[0]
        return AIMessage(content=SCRIPT[q].pop(0))
    if "한 무리" in system:
        return AIMessage(content="보고서: " + human.split("[무리 자료]\n")[1].splitlines()[0])
    if "반장 보고서를 모아" in system:
        return AIMessage(content="전체 요약: " + str(human.count("보고서: ")) + "개 무리")
    if "넷 중 하나로 분류" in system:
        return AIMessage(content=("global" if "전체" in human else "aggregate"))
    return AIMessage(content="답(가짜) 근거 " + str(system.count("[SIF")) + "건")


llm = RunnableLambda(fake_llm_fn)
rag_tmp = None


def fake_embed(text):
    kw = next((w for w in ["지게차", "사다리", "크레인"] if w in text), None)
    idx = next((i for i, c in enumerate(rag_tmp.case_ids) if kw and kw in rag_tmp.cases.iloc[i]["overview"]), 0)
    if "SIF00194" in text:
        idx = rag_tmp.row_of["SIF00194"]
    return rag_tmp.emb[idx]


# ── 1) 적재 ──
counts = S.load_graph(driver)
check("적재 수", counts == {"Accident": 2144, "Industry": 8, "Agent": 62, "RiskFactor": 115,
                          "IN_INDUSTRY": 2144, "INVOLVES": 1847, "HAS_RISK": 2144}, counts)
rag = S.SifGraphRAG(driver, embed_fn=fake_embed, llm=llm)
rag_tmp = rag
check("임베딩 순서 = cases 순서(md5 번호)", rag.verify_embedding_order())
check("구름다리: 벡터 번호표 = 그래프 case_id", rag.check_id_bridge())

# ── 2) 12 · 벡터 검색 ──
d = rag.retrieve("SIF00194", 4)
check("retrieve 1위 = 자기 자신", d[0]["chunk_id"] == "SIF00194", [x["chunk_id"] for x in d])
check("fetch_chunks 순서 유지", [x["chunk_id"] for x in rag.fetch_chunks(["SIF00010", "SIF00002"])] == ["SIF00010", "SIF00002"])

# ── 3) 13 · 확장 · RRF ──
ex = rag.expand(["SIF00194"], limit=5)
ids = [x["chunk_id"] for x in ex]
check("expand: 출발 사례는 결과에 없음", "SIF00194" not in ids and len(ids) == 5, ids)
check("expand: 이웃은 같은 위험요인·기인물 공유", all(x["links"] >= 1 for x in ex), [x["links"] for x in ex])
g = rag.run("MATCH (a:Accident {case_id:'SIF00194'})-[:HAS_RISK]->(f) RETURN f.is_other AS o, f.factor_id AS f")[0]
# 구름다리가 끊기면(섹션 번호 같은 다른 모양) 조용히 0개
check("번호표 모양이 다르면 0개(조용히)", rag.expand(["SIF00194-C001"]) == [])
fused = S.fuse([[{"chunk_id": c, "text": c} for c in "ABC"], [{"chunk_id": c, "text": c} for c in "CA"]])
check("fuse 손 계산", [x["chunk_id"] for x in fused] == ["A", "C", "B"]
      and abs(fused[0]["rrf"] - (1 / 61 + 1 / 62)) < 1e-12, [round(x["rrf"], 4) for x in fused])
try:
    S.fuse([["A", "B"]])
    check("fuse에 글자 목록 → TypeError", False)
except TypeError:
    check("fuse에 글자 목록 → TypeError", True)
h = rag.hybrid("SIF00194", 4, 5)
check("hybrid: 벡터·그래프 둘 다 포함", {x["source"] for x in h} == {"vector", "graph"}, [(x["chunk_id"], x["source"]) for x in h])
check("notes 각주", S.notes(h)[0].startswith("[1] SIF"), S.notes(h)[0])

# ── 4) 14 · Text2Cypher ──
check("스키마 글에 4 라벨", all(l in rag.schema for l in ["Accident", "Agent", "Industry", "RiskFactor"]))
check("EXPLAIN: 맞는 쿼리 통과", rag.explain_check("MATCH (a:Accident) RETURN count(a)") is None)
e1 = rag.explain_check("MATCH (a:Accident)-[:CAUSED_BY]->(g:Agent) RETURN g")
check("EXPLAIN: 지어낸 관계 반려", e1 and "CAUSED_BY" in e1, e1)
e2 = rag.explain_check("MATCH (a:Accident RETURN a")
check("EXPLAIN: 문법 오류 반려", e2 is not None)
try:
    rag.run_readonly("MATCH (a:Accident {case_id:'SIF00001'}) SET a.outcome_est = '사망' RETURN a")
    check("읽기 전용: 쓰기 거부", False)
except Exception as ex_:
    check("읽기 전용: 쓰기 거부", True, type(ex_).__name__)
check("쓰기 시도 뒤 그래프 그대로",
      rag.run("MATCH (a:Accident {case_id:'SIF00001'}) RETURN a.outcome_est AS o")[0]["o"] == "불명")

gold = S.load_gold()
check("gold CQ 5개", list(gold) == ["CQ1", "CQ2", "CQ3", "CQ4", "CQ5"])
r1, r2 = rag.run(gold["CQ1"][0]), rag.run(gold["CQ2"][0])
check("gold CQ1 = F0004 105", (r1[0]["id"], r1[0]["deaths"]) == ("F0004", 105))
check("gold CQ2 = 지게차 190", (r2[0]["agent"], r2[0]["cases"]) == ("지게차", 190))
r3 = rag.run(gold["CQ3"][0])
check("gold CQ3 = F0006 7개 업종", (r3[0]["id"], r3[0]["industries"]) == ("F0006", 7))
r4 = rag.run(gold["CQ4"][0])
check("gold CQ4 = SIF00194 7.8m", (r4[0]["case_id"], r4[0]["height_m"]) == ("SIF00194", 7.8))
r5 = rag.run(gold["CQ5"][0])[0]
check("gold CQ5 = 75.0 / 95.1 / 20.1", (r5["mfg_rate"], r5["non_rate"], r5["gap_pp"]) == (75.0, 95.1, 20.1))

Q2 = "사고의 원인이 되는 물체 상위 3개는?"
bad = "MATCH (a:Accident)-[:CAUSED_BY]->(g:Agent) RETURN g.agent_name AS agent, count(a) AS cases"
SCRIPT[Q2] = [bad, gold["CQ2"][0]]
res = rag.text2cypher(Q2)
check("재시도 루프: 1번 반려 후 통과", res["cypher"] == gold["CQ2"][0] and res["docs"][0]["text"].startswith("agent: 지게차"), res["docs"][:1])
SCRIPT["신용등급은?"] = [bad] * 3
check("끝내 반려 → docs 빈 목록", rag.text2cypher("신용등급은?")["docs"] == [])
check("to_docs: case_id가 근거 번호표",
      S.to_docs([{"case_id": "SIF00194", "height_m": 7.8}])[0]["chunk_id"] == "SIF00194")

import contextlib, io
for k, qq in S.CQ_QUESTIONS.items():
    SCRIPT[qq] = [gold[k][0]]
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    S.compare(S.load_gold(), lambda q, **p: rag.run(q, **p), rag.text2cypher, S.CQ_QUESTIONS)
check("compare: 정답을 그대로 쓰면 5/5 같음", buf.getvalue().count("— 같음") == 5, buf.getvalue()[-200:])

# ── 5) 15 · 전역 검색(map-reduce) ──
cids = rag.community_ids()
check("무리 = 업종 8개", len(cids) == 8, cids)
f = rag.community_facts("제조업")
check("제조업 재료: 1340건 · 사망 1005", (f["head"]["n"], f["head"]["deaths"]) == (1340, 1005), f["head"])
check("재료 글 모양", "상위 8개, 전체" in rag.facts_text("제조업", f) and rag.facts_text("금융및보험업", rag.community_facts("금융및보험업")).startswith("[무리 금융및보험업] 사례 2건"))
n0 = calls["llm"]
docs = rag.global_search("되풀이되는 위험요인은?")
check("map: 무리마다 보고서 1장(8장)", len(docs) == 8 and all(x["chunk_id"] is None and x["source"] == "global" for x in docs))
n1 = calls["llm"]
rag.global_search("되풀이되는 위험요인은?")
check("보관함: 둘째 판은 LLM 0회", calls["llm"] == n1 and n1 - n0 == 8 and len(rag.cache) == 8)
try:
    "\n\n".join(docs)
    check("docs를 그냥 join → TypeError", False)
except TypeError:
    check("docs를 그냥 join → TypeError", True)
check("reduce", rag.reduce_reports("q", docs).startswith("전체 요약: 8개 무리"))
t_all, t_top = rag.tally(), rag.tally(top=2)
tot = {r["risk"]: r["n"] for r in rag.run("MATCH (f:RiskFactor {is_other:false})<-[:HAS_RISK]-(a:Accident) RETURN coalesce(f.core_est, f.text) AS risk, count(a) AS n")}
check("검산: 전체를 올리면 그래프 합계와 같음", dict(t_all) == tot)
check("검산: 위 둘만 올리면 합계가 줄어듦", sum(v for _, v in t_top) < sum(tot.values()), (t_all[0], t_top[0]))
txt = " ".join(df for df in rag.cases["overview"])
check("몰아넣기 토큰 어림", S.approx_tokens(txt) > 100_000, f"{S.approx_tokens(txt):,}토큰")

check("core_est 없는 요인도 이름이 나옴(F0104)", "합선" in rag.doc_of(rag.cases[rag.cases.factor_id == "F0104"].index[0])["label"])
check("모든 위험요인 이름 있음", all(isinstance(k, str) for k, _ in t_all))

# ── 6) 12-3 분류 · 길 찾기 ──
basket = {c: S.rule_classify(q) for c, (q, _) in S.CARDS.items()}
check("규칙 분류 10/10", all(basket[c] == t for c, (_, t) in S.CARDS.items()), {c: b for c, b in basket.items() if b != S.CARDS[c][1]})
check("'전체에서 가장 많은 업종'은 집계(전역 아님)", S.rule_classify("전체에서 가장 많이 다루는 업종은?") == "aggregate")
check("LLM 분류", rag.classify("이 자료 전체의 경향은?") == "global" and rag.classify("몇 건?") == "aggregate")
SCRIPT[S.CARDS["S05"][0]] = [gold["CQ2"][0]]
out = rag.answer(S.CARDS["S05"][0])
check("answer(aggregate) → text2cypher", out["route"] == "text2cypher" and out["docs"][0]["text"].startswith("agent: 지게차"))
out = rag.answer(S.CARDS["S09"][0])
check("answer(global) → map-reduce", out["route"] == "global_search" and out["answer"].startswith("전체 요약") and len(out["notes"]) == 8)
out = rag.answer("SIF00194 지게차 사고 사례를 찾아 주세요", qtype="local")
check("answer(local) → hybrid + 각주", out["route"] == "hybrid" and out["notes"][0].startswith("[1]"))
SCRIPT["신용등급은 몇 등급?"] = [bad] * 3
out = rag.answer("신용등급은 몇 등급?", qtype="aggregate")
check("근거 없으면 LLM 없이 '찾지 못함'", out["answer"] == "근거에서 찾지 못했습니다.")

print("\n전체", "통과" if ok else "실패")
sys.exit(0 if ok else 1)
