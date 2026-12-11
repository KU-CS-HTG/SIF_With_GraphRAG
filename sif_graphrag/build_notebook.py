"""15_SIF_GraphRAG_사전지식_적용.ipynb 를 만든다. 셀 내용을 고칠 때는 여기서. 실행: python build_notebook.py"""
import nbformat as nbf

C = []
md = lambda s: C.append(nbf.v4.new_markdown_cell(s.strip("\n")))        # noqa: E731
code = lambda s: C.append(nbf.v4.new_code_cell(s.strip("\n")))          # noqa: E731

md("""
# SIF 사례에 GraphRAG 사전지식 적용 — 수업 12·13·14·15를 `sif_raw.json` 그래프에

수업의 공시 그래프(회사·지분) 대신 **SIF 사례 그래프**(`Accident`·`Industry`·`Agent`·`RiskFactor`)에서 같은 도구를 만듭니다. 이름은 수업 그대로입니다.

| 수업 | 도구 | 이 노트북에서 |
|---|---|---|
| 12 | `retrieve` · `generate` · 질문 유형 분류 · 길 찾기 | 기준 벡터 RAG, 카드 10장, `ROUTES` |
| 13 | `find_chunk_ids` → `expand` · `fuse`(RRF) · 각주 | 사례 번호(`case_id`)가 두 창고의 번호표 |
| 14 | `generate_cypher` · `explain_check` · `run_readonly` · `text2cypher` | 역량 질문 5개를 정답지로 평가 |
| 15 | 커뮤니티 요약 → map-reduce 전역 검색 | 업종 대분류 8개가 '무리' |

**준비물** — Neo4j(`NEO4J_PASSWORD`), `OPENAI_API_KEY`, BGE-M3(`sentence-transformers`). 임베딩은 `_data/sif_emb.npy`에 미리 계산돼 있어 **질문만** 임베딩합니다.
LLM이 쓰는 글은 실행마다 다릅니다. 그래프 숫자(사례 수 · 건수 · 정답 Cypher)는 늘 같습니다. 이 파일은 **실행 결과 없이** 저장돼 있습니다 — 위에서부터 실행하세요.
""")

md("## 0. 준비 — 접속 · 그래프 · 검색기")
code("""
import os, sys
from pathlib import Path
if Path.cwd().name == "sif_graphrag":
    sys.path.insert(0, ".")
else:
    sys.path.insert(0, "sif_graphrag")
import sif_rag as S
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()   # .env를 지금 폴더에서 위로 올라가며 찾는다
if not os.environ.get("NEO4J_PASSWORD") and os.environ.get("NEO4J_NO_AUTH") != "1":
    raise SystemExit("NEO4J_PASSWORD가 없습니다. .env(이 폴더나 위 폴더)에 NEO4J_PASSWORD=... 를 적고 커널을 다시 시작하세요. "
                     "인증을 끈 Neo4j라면 NEO4J_NO_AUTH=1")
driver = GraphDatabase.driver(os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
                              auth=None if os.environ.get("NEO4J_NO_AUTH") == "1" else ("neo4j", os.environ["NEO4J_PASSWORD"]))
driver.verify_connectivity()
print("neo4j 연결 완료")
""")
code("""
# 적재 — sif_neo4j 노트북을 이미 돌렸다면 건너뜁니다(그래프를 지우고 다시 넣으므로 재실행해도 같은 그래프).
with driver.session() as s:
    n = s.run("MATCH (a:Accident) RETURN count(a) AS n").single()["n"]
if n != 2144:
    print(S.load_graph(driver))
else:
    print("이미 적재됨 — 사례", n)
""")
code("""
rag = S.SifGraphRAG(driver)          # 벡터 창고(numpy) + 그래프 창고(Neo4j). embed_fn · llm은 처음 쓸 때 불러옵니다
print("임베딩", rag.emb.shape, "· 사례", len(rag.case_ids))
""")
md("""
**번호표 점검 먼저** — 13-2의 '일부러 틀려 보기'는 번호표 모양이 다르면 구름다리가 *조용히* 끊긴다는 것이었습니다. 여기서는 미리 확인합니다: ① 임베딩 행 순서가 `cases.csv` 순서인가(원본 개요의 md5 번호로 확인) ② 벡터 쪽 `case_id`가 그래프의 `(:Accident {case_id})`와 같은가.
""")
code("""
print("임베딩 행 순서 = 사례 순서:", rag.verify_embedding_order())
print("벡터 번호표 = 그래프 번호표:", rag.check_id_bridge())
""")

md("""
## 📦 12-1 · 기준 벡터 RAG — 그리고 어디서 틀리나

질문과 뜻이 가까운 사례 k개를 가져와 LLM에게 건넵니다(`retrieve` → `generate`). 사례 한두 건을 찾는 **국소 질문**은 잘 됩니다.
""")
code("""
q = "지게차가 후진하다 보행자와 부딪힌 사고 사례를 알려 주세요"
answer, docs = rag.ask_rag(q)
for d in docs:
    print(d["chunk_id"], "·", d["label"])
print("[챗봇 답 — 예시]", answer)
""")
md("**일부러 틀려 보기** — 세어야 하는 질문을 같은 방식으로 묻습니다. 4개를 펼쳐서는 '모두 몇 건'을 셀 수 없습니다(수업 Q2와 같은 모양). 그래프에 세어 시키면 어떨까요?")
code("""
q = "지게차가 기인물인 사고는 모두 몇 건인가?"
answer, docs = rag.ask_rag(q)
print("[벡터 RAG 답 — 예시]", answer)
print("[그래프에 세어 시킨 답]", rag.run("MATCH (:Agent {agent_name:'지게차'})<-[:INVOLVES]-(a:Accident) RETURN count(a) AS n"))
""")
md("**바꿔 보기** — `k`를 4 · 10 · 50으로 바꿔도 가져온 사례 수가 곧 '건수'가 되지는 않습니다. 가져온 것은 늘 '닮은 쪽'일 뿐 '전부'가 아니기 때문입니다.")

md("""
## 📦 12-3 · 질문 유형 분류 — 도서관 사서

SIF 질문 카드 열 장입니다. 수업과 같이 **손으로 먼저** 바구니(`local` · `multi_hop` · `aggregate` · `global`)에 나눠 담아 보세요. 카드 S04~S08은 역량 질문(CQ) 5개입니다.
""")
code("S.show_cards()")
code("""
basket = {                      # ← 카드 번호 → 유형 (내 답으로 채우기)
    "S01": "local",
    "S02": "local",
    # S03 ~ S10을 채워 보세요
}
S.check_cards(basket)
""")
code("""
# 낱말 규칙 분류(LLM 없는 기준선)와 LLM 분류를 나란히
for cid, (q, want) in S.CARDS.items():
    print(cid, f"{want:<10} 규칙 {S.rule_classify(q):<10} LLM {rag.classify(q):<10}", q[:30])
""")
md("""
규칙 분류는 카드 열 장에 맞춰 짠 **기준선**입니다 — 새 질문에서는 틀릴 수 있습니다(예: '전체에서 가장 많이 다루는 업종은?'은 낱말 '전체' 때문에 `global`로 보내기 쉽지만 실제로는 세는 질문이라 `aggregate`입니다. 15 노트북의 직접 실험이 보여 준 것과 같은 이유 — map 단계의 반장은 자기 무리밖에 모릅니다). 그래서 `classify`는 LLM 분류가 넷 밖의 말을 하면 규칙으로 돌아갑니다.

## 📦 12-4 · 길 찾기 — `ROUTES`
""")
code("""
for qtype, fn in S.ROUTES.items():
    print(f"{S.QTYPE_NAMES[qtype]:<6}({S.LIBRARIAN[qtype]}) → {fn}")
""")
md("수업 12는 국소 사실을 `graph_expand`로 보냈고, 13에서 벡터와 그래프를 RRF로 합치는 쪽이 낫다는 것을 봤으니 여기서는 `hybrid`(= `fuse`)로 보냅니다.")

md("""
## 📦 13 · 벡터로 진입 → 그래프로 확장 → 순위표 합치기

- **벡터 창고**: `find_chunk_ids(question, k)` — 질문 → 사례 번호 k개
- **그래프 창고**: `expand(ids)` — 출발 사례와 **같은 위험요인 · 같은 기인물**로 이어진 이웃 사례(이어진 선이 많은 순, 같으면 질문과 가까운 순). `'기타 분류'` 위험요인은 '같은 요인'이 아니라서 건너뜁니다.
""")
code("""
q = "리프트 운반구가 이탈해 추락한 사고"
seeds = rag.find_chunk_ids(q)
print("출발 사례:", seeds)
for d in rag.expand(seeds, question=q):
    print(d["chunk_id"], "·", d["label"], "· 이어진 선", d["links"])
""")
md("**일부러 틀려 보기** — 번호표 모양이 다르면 오류 없이 0개입니다(13-2). 벡터 창고의 번호에 꼬리를 붙여 봅니다.")
code("""
print("꼬리를 붙인 번호표로 확장:", len(rag.expand([c + "-C001" for c in seeds])), "개")
print("원래 번호표로 확장:", len(rag.expand(seeds)), "개")
""")
md("**순위표 합치기(RRF)** — 벡터 심사위원과 그래프 심사위원을 합칩니다.")
code("""
rankings = [rag.retrieve(q, 4), rag.graph_expand(q, 4)]
fused = S.fuse(rankings)
S.rank_table(fused[:8], rankings, ["벡터", "그래프"])
""")
code("""
# 근거 링크(각주) — 답 아래에 근거 사례를 붙입니다
top = fused[:5]
print("[챗봇 답 — 예시]", rag.generate(q, top))
for line in S.notes(top):
    print(line)
""")
md("**일부러 틀려 보기** — `fuse`에 사전 목록이 아니라 번호표 글자 목록을 넣으면? 수업과 같은 `TypeError`입니다. 이 셀에서 '모두 실행'은 멈춥니다.")
code('S.fuse([["SIF00001", "SIF00002"], ["SIF00002"]])')

md("""
## 📦 14 · Text2Cypher — 세어야 하는 질문은 그래프에게

통역사(LLM)에게 **스키마**(용어집)와 **번역 예문**을 주고 Cypher를 쓰게 합니다. SIF 그래프는 약속이 몇 가지 있어(사망 여부는 `outcome_est` 추정값, `'기타 분류'` 제외, '분류 불가'는 관계 없음) 시스템 메시지에 적어 뒀습니다 — 수업에서 `Party`를 쓰라고 한 줄을 덧붙인 것과 같은 일입니다.
""")
code("""
print(rag.schema)
print("—", len(rag.schema.splitlines()), "줄")
""")
code("""
print(S.SYSTEM_T2C[:900], "…")
print(S.EXAMPLES.count("# 질문:"), "개의 번역 예문 — 역량 질문 5개와 겹치지 않는 질문으로")
""")
code("""
q = S.CQ_QUESTIONS["CQ2"]
cypher = rag.generate_cypher(q)
print("[생성한 Cypher — 예시]\\n" + cypher)
print("EXPLAIN 검사 →", rag.explain_check(cypher))
print(rag.run_readonly(cypher))
""")
md("**일부러 틀려 보기 ①** — 용어집(스키마)을 빼면? 없는 이름을 지어냅니다.")
code("""
bad = rag.generate_cypher(S.CQ_QUESTIONS["CQ1"], schema="")
print(bad)
print("EXPLAIN 검사 →", rag.explain_check(bad))
""")
md("**일부러 틀려 보기 ②** — 맞춤법 검사기(`EXPLAIN`)는 **없는 이름**과 **문법**을 잡지만 **뜻이 다른 쿼리**는 못 잡습니다. CQ4 '사망으로 이어지지 않은 추락 중 가장 높은 곳'은 '사망 아님'을 어떻게 읽느냐에 따라 답이 갈립니다. 둘 다 검사를 통과합니다.")
code("""
strict = "MATCH (a:Accident {is_fall_est:true, outcome_est:'부상'}) WHERE a.height_m_est IS NOT NULL RETURN a.case_id AS case_id, a.height_m_est AS m ORDER BY m DESC LIMIT 1"
loose = "MATCH (a:Accident {is_fall_est:true}) WHERE a.outcome_est <> '사망' AND a.height_m_est IS NOT NULL RETURN a.case_id AS case_id, a.height_m_est AS m ORDER BY m DESC LIMIT 1"
for name, c in [("엄격(결과에 '부상'이 적힘)", strict), ("느슨('사망' 언급 없음 전부, 불명 포함)", loose)]:
    print(name, "· EXPLAIN →", rag.explain_check(c), "·", rag.run_readonly(c))
print("→ 7.8m와 20m. 어느 쪽이 '정답'인지는 쿼리가 아니라 질문의 정의가 정합니다 — 시스템 메시지에 약속으로 적어 둔 이유.")
""")
code("""
# 읽기 전용 열람실 — 쓰기는 실행 전에 거부됩니다
try:
    rag.run_readonly("MATCH (a:Accident {case_id:'SIF00001'}) SET a.outcome_est = '사망' RETURN a")
except Exception as e:
    print(type(e).__name__, "—", str(e)[:120])
print(rag.run("MATCH (a:Accident {case_id:'SIF00001'}) RETURN a.outcome_est AS outcome_est"))   # 그대로
""")
code("""
# 재시도 루프 — 반려되면 까닭을 붙여 다시, 최대 3번
result = rag.text2cypher("제조업에서 사고 신용등급이 가장 낮은 업체는?")
print("마지막 Cypher:", result["cypher"].replace("\\n", " "))
print("docs:", result["docs"], " ← 그래프에 없는 정보라 끝내 빈 목록(모른다)")
""")
md("**평가** — 역량 질문 5개의 정답(`sif_design/sif_cq.cypher`의 손으로 짠 Cypher)과 `text2cypher`의 답을 견줍니다.")
code("""
S.compare(S.load_gold(), lambda q, **p: rag.run(q, **p), rag.text2cypher, S.CQ_QUESTIONS)
""")
md("""
정답과 **다름**이 나오면 `rag.text2cypher(질문)["cypher"]`를 정답과 나란히 읽어 어디서 갈렸는지 봅니다(`'기타 분류'` · `불명` 처리 · 엄격/느슨 정의 등). 고칠 곳은 대개 시스템 메시지의 약속이나 번역 예문입니다 — 수업에서 직접 `Party` 한 줄을 넣어 고친 것과 같습니다.

## 📦 15 · 커뮤니티 요약과 전역 검색 — 반장 보고서 → 전체 요약

SIF에는 GDS로 편성한 `community`가 없습니다. 스키마가 이미 사례를 8개로 묶어 두므로 **업종 대분류 8개를 '무리'**로 씁니다. 무리마다 ① 재료(그래프에 물은 확정값) ② 반장 보고서(LLM이 쓴 글)입니다.
""")
code("""
print(rag.community_ids())
facts = rag.community_facts("전기가스증기수도사업")
print(facts["head"])
print(rag.facts_text("전기가스증기수도사업", facts))
""")
code("""
# 큰 업종은 위험요인이 수십 종 — 보고서에는 위 8개만 올립니다
print(rag.facts_text("제조업", rag.community_facts("제조업")))
""")
code("""
Q_GLOBAL = "이 사례 모음 전체에서 가장 많이 되풀이되는 위험요인 셋은?"
print("[제조업 반장 보고서 — 예시]")
print(rag.summarize_community("제조업", Q_GLOBAL))
""")
md("**일부러 틀려 보기** — 반장 없이 사례 개요를 전부 한 프롬프트에 몰아넣으면? LLM에 보내지 않고 길이만 잽니다.")
code("""
all_text = "\\n".join(rag.cases["overview"])
print("개요만 모아도", f"{S.approx_tokens(all_text):,}", "토큰(어림)")
for cid in rag.community_ids():
    print(f"무리 {cid}의 자료 —", S.approx_tokens(rag.facts_text(cid, rag.community_facts(cid))), "토큰(어림)")
""")
code("""
# map — 무리마다 보고서 한 장 → docs (보고서 하나 = 문서 하나, chunk_id는 None)
docs = rag.global_search(Q_GLOBAL)
for d in docs:
    print(d["community"], d["source"], d["chunk_id"], "|", d["text"][:40], "…")
# 보관함 — 같은 (무리, 질문)이면 보고서를 다시 쓰지 않는다
print("보관함", len(rag.cache), "장")
rag.global_search(Q_GLOBAL)
print("두 번째 전역 검색 뒤", len(rag.cache), "장 (LLM 호출 없음)")
""")
md("**일부러 틀려 보기** — 보고서 `docs`를 그냥 `join`하면 `TypeError`(사전이라서). 이름표를 붙여 이어야 합니다(`reduce_reports`). 이 셀에서 '모두 실행'은 멈춥니다.")
code('"\\n\\n".join(docs)')
code("""
# reduce — 보고서를 모아 전체 요약 한 번
print("[전체 요약 — 예시]")
print(rag.reduce_reports(Q_GLOBAL, docs))
""")
md("**검산** — 전체 요약은 LLM이 쓴 글이니 숫자를 그래프로 확인합니다. 반장이 위험요인을 위 N개만 적어 올리면 합계가 어떻게 줄어드는지도 봅니다.")
code("""
print("모두 적어 올리면 —", [(k[:20], v) for k, v in rag.tally()[:3]])
print("위 둘만 적어 올리면 —", [(k[:20], v) for k, v in rag.tally(top=2)[:3]])
""")
md("""
**한계** — map 단계의 반장은 자기 무리만 압니다. '전체에서 가장 많은 업종은?'처럼 *무리를 가로질러 세는* 질문은 전역 검색이 아니라 `aggregate`(Text2Cypher)로 보내야 정확합니다 — 그래서 `rule_classify`가 이 말투를 집계로 분류합니다.

## 📦 합치기 — 질문 하나로 `answer()`

질문 → 유형 분류 → 길(`ROUTES`) → 근거(docs) → 답 + 각주. 이 한 줄 흐름이 LangGraph의 노드 넷(`classify` → `route` → `search` → `generate`)이 됩니다.
""")
code("""
for cid in ["S01", "S03", "S05", "S09"]:
    q = S.CARDS[cid][0]
    out = rag.answer(q)
    print(f"■ {cid} {q}\\n  유형 {out['qtype']} → {out['route']} · 근거 {len(out['docs'])}개")
    print("  [답 — 예시]", out["answer"][:200].replace("\\n", " "))
    for line in out["notes"][:3]:
        print("  ", line)
""")
code("""
# 근거가 없는 질문 — LLM에게 묻지 않고 '찾지 못했습니다'(수업: 빈 docs = 모른다)
print(rag.answer("이 사고들 중 가장 보험금이 많이 나온 사고는?", qtype="aggregate")["answer"])
""")

nb = nbf.v4.new_notebook()
nb["cells"] = C
nb["metadata"] = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}}
nbf.write(nb, "15_SIF_GraphRAG_사전지식_적용.ipynb")
print(len(C), "cells")
