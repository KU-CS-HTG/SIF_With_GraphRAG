"""SIF 사례 GraphRAG — 수업 12·13·14(RAG→GraphRAG · 벡터+그래프 · Text2Cypher)의 도구를 SIF 그래프에 옮긴 것.

수업 이름을 그대로 쓴다. 검색 함수는 모두 `question → docs`(근거 목록)이고, docs의 한 칸은
    {"chunk_id": 사례 번호(case_id) 또는 None, "text": 글, "source": 어느 검색 함수가 찾았나, ...}
이다. 수업의 chunk_id(문단 번호표)가 여기서는 case_id(SIF00001~)다 — 벡터 쪽 행 번호와
Neo4j의 (:Accident {case_id})가 같은 번호표를 쓴다(13-2의 '두 창고에 붙인 같은 번호표').

LangGraph로 옮길 때는 이 함수들이 그대로 노드가 된다(상태 = question · qtype · docs · answer).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import logging

import numpy as np
import pandas as pd

logging.getLogger("neo4j.notifications").setLevel(logging.ERROR)   # 알림은 explain_check가 요약에서 직접 읽는다 — 드라이버가 같은 알림을 경고로 또 찍지 않게

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                                   # 프로젝트 루트(preprocess · sif_design · _data가 있는 곳)

QTYPE_NAMES = {"local": "국소 사실", "multi_hop": "다중 홉", "aggregate": "집계", "global": "전역"}
LIBRARIAN = {"local": "사전 찾기", "multi_hop": "여러 책 대조", "aggregate": "장부 세기", "global": "개관 쓰기"}
# 12-4의 길 찾기 표. 국소 사실은 13에서 배운 '벡터+그래프 결과 융합'(hybrid)으로 보낸다.
ROUTES = {"local": "hybrid", "multi_hop": "text2cypher", "aggregate": "text2cypher", "global": "global_search"}


# ── 질문 카드(12-3 손으로 분류하기) ───────────────────────────────────
CARDS = {
    "S01": ("지게차 전도 사고 사례를 찾아 주세요", "local"),
    "S02": ("SIF00194 사례의 업종·기인물·위험요인은?", "local"),
    "S03": ("사다리 사고와 같은 위험요인으로 다른 업종에서 난 사고는?", "multi_hop"),
    "S04": ("제조업에서 가장 자주 사망으로 이어진 위험 요인은?", "aggregate"),          # CQ1
    "S05": ("사고의 원인이 되는 물체 상위 3개는?", "aggregate"),                       # CQ2
    "S06": ("같은 위험요인이 여러 업종에 걸쳐 나타나는 것은?", "aggregate"),            # CQ3
    "S07": ("사망으로 이어지지 않은 추락 사고 중 가장 높이서 떨어진 경우는 몇 m인가?", "aggregate"),   # CQ4
    "S08": ("제조업과 비제조업 사고의 사망률 차이는?", "aggregate"),                   # CQ5
    "S09": ("이 사례 모음 전체에서 되풀이되는 위험은 무엇인가?", "global"),
    "S10": ("업종별로 사고의 특징을 개관해 주세요", "global"),
}


CQ_QUESTIONS = {f"CQ{i}": CARDS[c][0] for i, c in enumerate(["S04", "S05", "S06", "S07", "S08"], start=1)}   # 역량 질문 5개 = 카드 S04~S08


def show_cards() -> None:
    for cid, (q, _) in CARDS.items():
        print(f"{cid}  {q}")


def check_cards(basket: dict[str, str]) -> None:
    """내 분류와 기준 분류를 견준다(수업 check_cards와 같은 쓰임)."""
    same = [c for c, t in basket.items() if CARDS[c][1] == t]
    print(f"기준과 같은 카드 {len(same)}/{len(CARDS)}")
    for c in CARDS:
        if basket.get(c) != CARDS[c][1]:
            print(f"  ✗ {c} {CARDS[c][0]} — 내 답 {basket.get(c)} · 기준 {CARDS[c][1]}")


def rule_classify(question: str) -> str:
    """낱말 규칙으로 하는 질문 유형 분류 — LLM 없이 쓰는 기준선. 순서가 중요하다(전역 → 집계 → 다중 홉 → 국소)."""
    q = re.sub(r"\s+", " ", question)
    if re.search(r"전체|전반|개관|되풀이|경향|대표적|요약", q) and not re.search(r"몇|상위|비율|사망률|가장|최고|최대", q):
        return "global"
    if re.search(r"몇|상위|하위|가장|최고|최대|최소|비율|사망률|차이|평균|건수|개수|얼마|여러 업종", q):
        return "aggregate"
    if re.search(r"같은 .{1,15}(으로|로|에서)? ?(다른|그 밖)|와 같은 .{1,15}(다른|그 밖)|이어진|연결된", q):
        return "multi_hop"
    return "local"


# ── 순수 파이썬 도우미(13-3 RRF · 14-5 to_docs · 13-4 각주) ─────────────
def fuse(rankings: list[list[dict]], k: int = 60) -> list[dict]:
    """순위표 여럿 → 합친 순위표 하나(RRF: 순위의 역수 1/(k+순위)를 더한다). 순위표마다 docs(사전 목록)를 받는다."""
    scores, first = {}, {}
    for docs in rankings:
        for rank, d in enumerate(docs, start=1):
            key = d["chunk_id"] or d["text"]                       # 번호표가 없으면 글로 묶는다
            scores[key] = scores.get(key, 0) + 1 / (k + rank)
            first.setdefault(key, d)
    out = []
    for key in sorted(scores, key=lambda x: -scores[x]):           # 같은 점수면 먼저 본 것이 앞(안정 정렬)
        out.append({**first[key], "rrf": scores[key]})
    return out


def to_docs(rows: list[dict]) -> list[dict]:
    """Cypher 결과 행 → docs. case_id 칸이 있으면 근거 번호표로 쓴다(14-5와 같은 모양)."""
    docs = []
    for row in rows:
        parts = [f"{k}: {v}" for k, v in row.items() if k != "case_id"]
        if "case_id" in row:
            parts.insert(0, f"case_id: {row['case_id']}")
        docs.append({"text": " · ".join(parts), "chunk_id": row.get("case_id"), "source": "cypher"})
    return docs


def notes(docs: list[dict]) -> list[str]:
    """근거 링크(13-4) — 근거마다 한 줄 각주."""
    lines = []
    for n, d in enumerate(docs, start=1):
        cid = d["chunk_id"] or d.get("label", "요약")
        lines.append(f"[{n}] {cid} · {d.get('label', d['source'])}")
    return lines


def rank_table(fused: list[dict], rankings: list[list[dict]], names: list[str]) -> None:
    """합친 순위와, 문단마다 두 심사위원이 매긴 순위를 나란히 찍는다."""
    pos = []
    for docs in rankings:
        pos.append({(d["chunk_id"] or d["text"]): i for i, d in enumerate(docs, start=1)})
    for n, d in enumerate(fused, start=1):
        key = d["chunk_id"] or d["text"]
        cells = " · ".join(f"{nm} {p[key]}위" if key in p else f"{nm} —" for nm, p in zip(names, pos))
        print(f"{n:>2}. {key}  {d['rrf']:.4f}  ({cells})")


def approx_tokens(text: str) -> int:
    """토큰 어림 — 한국어 글자 1개 ≈ 토큰 0.6개(15-2 · 12-6과 같은 가정)."""
    return round(len(text) * 0.6)


def count_hits(docs: list[dict], needed: list[str]) -> list[str]:
    got = {d["chunk_id"] for d in docs}
    found = [c for c in needed if c in got]
    print(f"[근거 확인] 필요한 사례 {len(needed)}개 중 {len(found)}개")
    return found


# ── 그래프 쪽 ───────────────────────────────────────────────────────
def load_graph(driver, csv_dir: Path | str | None = None, schema_file: Path | str | None = None) -> dict:
    """sif_neo4j 노트북의 적재와 같은 일을 APOC 없이 한다. 그래프를 비우고 다시 넣는다(재실행 안전)."""
    csv_dir = Path(csv_dir or ROOT / "preprocess" / "out")
    schema_file = Path(schema_file or ROOT / "sif_design" / "sif_schema.cypher")

    def rd(name):
        return pd.read_csv(csv_dir / f"{name}.csv", encoding="utf-8-sig", dtype=str)

    def rows(df):
        return df.astype(object).where(df.notna(), None).to_dict("records")

    cases, inds, agents, facs = rd("cases"), rd("industries"), rd("agents"), rd("factors")
    b = lambda s: None if s is None else str(s).lower() == "true"          # noqa: E731
    f = lambda s: None if s is None else float(s)                           # noqa: E731
    case_rows = rows(cases)
    for r in case_rows:
        r["is_fall_est"], r["height_m_est"] = b(r["is_fall_est"]), f(r["height_m_est"])
    ind_rows = rows(inds)
    for r in ind_rows:
        r["is_manufacturing"] = b(r["is_manufacturing"])
    fac_rows = rows(facs)
    for r in fac_rows:
        r["is_other"] = b(r["is_other"])

    def w(query, **p):
        with driver.session() as s:
            s.run(query, **p).consume()

    w("MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS")
    with driver.session() as s:
        for name in [r["name"] for r in s.run("SHOW CONSTRAINTS YIELD name").data()]:
            s.run(f"DROP CONSTRAINT {name}").consume()
        for name in [r["name"] for r in s.run("SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP'").data()]:
            s.run(f"DROP INDEX {name}").consume()
    text = "\n".join(l for l in schema_file.read_text(encoding="utf-8").splitlines() if not l.startswith("//"))
    for stmt in [t.strip() for t in text.split(";") if t.strip()]:
        w(stmt)
    w("UNWIND $r AS row MERGE (i:Industry {industry_name: row.industry_name}) SET i.is_manufacturing = row.is_manufacturing", r=ind_rows)
    w("UNWIND $r AS row MERGE (:Agent {agent_name: row.agent_name})", r=rows(agents))
    w("UNWIND $r AS row MERGE (f:RiskFactor {factor_id: row.factor_id}) "
      "SET f.text = row.text, f.core_est = row.core_est, f.is_other = row.is_other", r=fac_rows)
    w("UNWIND $r AS row MERGE (a:Accident {case_id: row.case_id}) SET a.overview = row.overview, "
      "a.outcome_est = row.outcome_est, a.is_fall_est = row.is_fall_est, a.height_m_est = row.height_m_est, "
      "a.height_rule = row.height_rule", r=case_rows)
    w("UNWIND $r AS row MATCH (a:Accident {case_id: row.case_id}) MATCH (i:Industry {industry_name: row.industry_name}) "
      "MERGE (a)-[:IN_INDUSTRY]->(i)", r=case_rows)
    w("UNWIND $r AS row MATCH (a:Accident {case_id: row.case_id}) MATCH (g:Agent {agent_name: row.agent_name}) "
      "MERGE (a)-[:INVOLVES]->(g)", r=case_rows)
    w("UNWIND $r AS row MATCH (a:Accident {case_id: row.case_id}) MATCH (f:RiskFactor {factor_id: row.factor_id}) "
      "MERGE (a)-[:HAS_RISK]->(f)", r=case_rows)
    with driver.session() as s:
        counts = {r["l"]: r["n"] for r in s.run("MATCH (n) RETURN labels(n)[0] AS l, count(n) AS n").data()}
        counts.update({r["t"]: r["n"] for r in s.run("MATCH ()-[r]->() RETURN type(r) AS t, count(r) AS n").data()})
    return counts


def graph_schema(driver) -> str:
    """그래프에 물어 스키마 글을 만든다(14-1의 graph_schema와 같은 쓰임, APOC 없이)."""
    with driver.session() as s:
        props = s.run("CALL db.schema.nodeTypeProperties() YIELD nodeLabels, propertyName, propertyTypes "
                      "RETURN nodeLabels[0] AS l, propertyName AS p, propertyTypes[0] AS t ORDER BY l, p").data()
        rels = s.run("MATCH (a)-[r]->(b) RETURN DISTINCT labels(a)[0] AS a, type(r) AS r, labels(b)[0] AS b ORDER BY a, r, b").data()
    by: dict[str, list[str]] = {}
    for r in props:
        by.setdefault(r["l"], []).append(f"{r['p']}: {str(r['t']).upper()}")
    lines = ["Node properties:"] + [f"{l} {{{', '.join(ps)}}}" for l, ps in by.items()]
    lines += ["Relationships:"] + [f"(:{r['a']})-[:{r['r']}]->(:{r['b']})" for r in rels]
    return "\n".join(lines)


def load_gold(path: Path | str | None = None) -> dict[str, tuple[str, dict]]:
    """sif_design/sif_cq.cypher에서 CQ1~CQ5(보조 질의 -b는 뺀다)를 읽는다. 질문 → (Cypher, 파라미터)."""
    path = Path(path or ROOT / "sif_design" / "sif_cq.cypher")
    gold = {}
    for block in [b.strip() for b in path.read_text(encoding="utf-8").split(";") if b.strip()]:
        title = next(l for l in block.splitlines() if l.startswith("//"))[3:]
        key = title.split()[0]
        if re.fullmatch(r"CQ\d", key):
            gold[key] = ("\n".join(l for l in block.splitlines() if not l.startswith("//")), {})
    return gold


def compare(gold: dict, run, text2cypher, labels: dict | None = None) -> None:
    """정답(손으로 짠 Cypher)과 text2cypher의 답을 견준다 — 정답 첫 행의 값이 답에 모두 들어 있으면 '같음'."""
    for key, (query, params) in gold.items():
        want = run(query, **params)
        got = text2cypher((labels or {}).get(key, key))["docs"]
        text = " | ".join(d["text"] for d in got)
        first = [str(v) for v in want[0].values()] if want else []
        same = bool(want) and all(v in text for v in first)
        print(f"{key}  정답 첫 행 {[v[:24] for v in first]} · text2cypher 행 {len(got)}개 — {'같음' if same else '다름'}")


# ── 프롬프트 ────────────────────────────────────────────────────────
SYSTEM_T2C = """당신은 자연어 질문을 Neo4j Cypher 읽기 쿼리로 옮기는 통역사입니다.
규칙
- 아래 [스키마]에 있는 라벨 · 관계 타입 · 프로퍼티만 씁니다.
- 읽기 쿼리(MATCH · WHERE · RETURN)만 씁니다.
- [반려된 쿼리]와 [오류]가 붙어 오면, 그 오류를 고친 Cypher를 다시 씁니다.
- 설명 없이 Cypher 한 덩어리만 답합니다.
이 그래프의 약속
- 사고 결과는 Accident.outcome_est 하나입니다: '사망' · '부상' · '불명'(사망도 부상도 안 적힘). 개요 문장에서 규칙으로 뽑은 추정값입니다.
- '사망하지 않은'은 outcome_est <> '사망'(불명 포함)이고, 결과에 '부상'이 적힌 것만이면 outcome_est = '부상'입니다.
- 제조업은 Industry {{industry_name:'제조업'}}(is_manufacturing = true)이고, 업종은 대분류 8개뿐입니다.
- 위험요인의 이름은 RiskFactor.core_est입니다(없으면 text). '기타 분류' 위험요인(is_other = true)은 사례마다 내용이 달라, 위험요인을 세거나 견줄 때는 is_other = false만 씁니다.
- 기인물이 '분류 불가'인 사례는 INVOLVES 관계가 없습니다. 기인물 이름은 Agent.agent_name입니다.
- 추락 여부는 Accident.is_fall_est(참/거짓), 높이는 Accident.height_m_est(미터, 없을 수 있음)입니다.
- 사례를 고르면 근거 확인용으로 case_id를 함께 돌려줍니다.

[스키마]
{schema}

[번역 예문]
{examples}"""

# 번역 예문 — CQ 5개와 겹치지 않는 질문으로(14-2: 예문에 답을 넣어 주면 평가가 되지 않는다)
EXAMPLES = """# 질문: 업종별 사고 건수는?
MATCH (i:Industry)<-[:IN_INDUSTRY]-(a:Accident)
RETURN i.industry_name AS industry, count(a) AS cases
ORDER BY cases DESC

# 질문: 지게차가 관련된 사고에서 가장 많이 나온 위험요인은?
MATCH (:Agent {agent_name: '지게차'})<-[:INVOLVES]-(a:Accident)-[:HAS_RISK]->(f:RiskFactor {is_other: false})
RETURN f.factor_id AS id, f.core_est AS risk, count(a) AS cases
ORDER BY cases DESC, id LIMIT 1

# 질문: 10m 이상 높이에서 떨어져 사망한 사례는?
MATCH (a:Accident {is_fall_est: true, outcome_est: '사망'})
WHERE a.height_m_est >= 10
RETURN a.case_id AS case_id, a.height_m_est AS height_m, a.overview AS overview
ORDER BY height_m DESC

# 질문: SIF00194의 업종과 기인물과 위험요인은?
MATCH (a:Accident {case_id: 'SIF00194'})-[:IN_INDUSTRY]->(i:Industry)
OPTIONAL MATCH (a)-[:INVOLVES]->(g:Agent)
MATCH (a)-[:HAS_RISK]->(f:RiskFactor)
RETURN a.case_id AS case_id, i.industry_name AS industry, g.agent_name AS agent, f.core_est AS risk"""

SYSTEM_ANSWER = """당신은 산업재해 사례(SIF)를 찾아 답하는 안전관리 보조 챗봇입니다.
아래 [근거]만 쓰고, 근거에 없는 내용은 '근거에서 찾지 못했습니다'라고 말합니다. 한국어로 간결하게 답합니다.
- 사례를 말할 때는 [case_id]를 붙입니다.
- 사망·부상·추락·높이는 개요 문장에서 규칙으로 뽑은 추정값이니, 숫자를 답할 때 '추정'임을 한 번 밝힙니다.

[근거]
{context}"""

MAP_SYSTEM = """당신은 한 무리(커뮤니티 = 업종 대분류 하나)의 반장입니다. 아래 [무리 자료]만 읽고, [질문]에 답하는 데 필요한 것을 보고서 한 단락(2~3문장)으로 씁니다.
규칙
- 자료에 있는 숫자 · 위험요인 · 기인물만 씁니다. 사망·부상은 개요에서 뽑은 추정값입니다.
- 위험요인과 기인물은 사례 수와 함께, 많은 것부터 하나도 빼지 않고 씁니다(자료에 '상위 N개'라고 되어 있으면 그 N개).
- 이 무리 자료에 질문의 답이 없으면 '이 무리 자료에는 없음'이라고만 씁니다."""

REDUCE_SYSTEM = """당신은 반장 보고서를 모아 전체 요약을 쓰는 사람입니다. 아래 [반장 보고서]만 읽고 [질문]에 답합니다.
규칙
- 보고서에 있는 내용만 씁니다. 답이 없으면 '확인할 수 없습니다'라고 말합니다.
- 여러 무리에 되풀이되는 것부터, 무리마다의 사례 수를 더해 많은 순으로 씁니다.
- 어느 무리(업종)에서 나왔는지 이름을 붙입니다. 사망·부상은 추정값임을 한 번 밝힙니다."""

SYSTEM_CLASSIFY = """질문을 답을 얻는 방법에 따라 넷 중 하나로 분류하고, 낱말 하나만 답합니다.
local — 사례 한두 건을 찾아 읽으면 되는 질문(비슷한 사고 찾기, 특정 사례의 속성)
multi_hop — 사례·위험요인·업종·기인물 사이를 두 번 이상 건너야 하는 질문
aggregate — 개수 · 순위 · 비율 · 최댓값처럼 전체를 세어야 하는 질문
global — 자료 전체의 경향이나 업종별 개관을 묻는 질문"""


# ── 본체 ────────────────────────────────────────────────────────────
class SifGraphRAG:
    """벡터 창고(numpy 임베딩) + 그래프 창고(Neo4j)를 묶은 SIF 검색기. 필요한 것은 모두 인자로 바꿔 끼울 수 있다.

    embed_fn : str → 정규화된 벡터(BGE-M3와 같은 1024차원). 없으면 BAAI/bge-m3를 처음 쓸 때 불러온다.
    llm      : LangChain 챗 모델(Runnable). 없으면 ChatOpenAI(SIF_LLM_MODEL 환경 변수, 기본 gpt-6-luna).
    """

    def __init__(self, driver, embed_fn=None, llm=None, data_dir: Path | str | None = None,
                 csv_dir: Path | str | None = None):
        self.driver = driver
        self._embed_fn, self._llm = embed_fn, llm
        data_dir = Path(data_dir or ROOT / "_data")
        csv_dir = Path(csv_dir or ROOT / "preprocess" / "out")
        self.cases = pd.read_csv(csv_dir / "cases.csv", encoding="utf-8-sig", dtype=str).set_index("case_id", drop=False)
        self.factors = pd.read_csv(csv_dir / "factors.csv", encoding="utf-8-sig", dtype=str).set_index("factor_id")
        self.emb = np.load(data_dir / "sif_emb.npy")
        self.case_ids = self.cases["case_id"].tolist()            # 임베딩 행 i ↔ case_ids[i] (원본 순서)
        assert self.emb.shape[0] == len(self.case_ids), "임베딩 행 수와 사례 수가 다릅니다"
        self.row_of = {c: i for i, c in enumerate(self.case_ids)}
        self._schema = None
        self.cache: dict = {}                                    # 15: (무리, 질문, top) → 반장 보고서
        self._examples = EXAMPLES

    # ---- 점검(수업의 '일부러 틀려 보기'를 미리 막는 것) ----
    def verify_embedding_order(self, raw_json: Path | str | None = None, ids_json: Path | str | None = None) -> bool:
        """임베딩 행 순서 = cases.csv 순서인지, 원본 개요의 md5 번호(sif_emb_ids.json)로 확인한다."""
        raw = json.loads(Path(raw_json or ROOT / "sif_raw.json").read_text(encoding="utf-8"))
        ids = json.loads(Path(ids_json or ROOT / "_data" / "sif_emb_ids.json").read_text(encoding="utf-8"))
        mine = ["SIF-" + hashlib.md5(r["disasterOverview"].strip().encode("utf-8")).hexdigest()[:8] for r in raw]
        return mine == ids and len(raw) == len(self.case_ids)

    def check_id_bridge(self) -> bool:
        """13-2의 구름다리: 벡터 쪽 번호표가 그래프의 (:Accident {case_id})와 모두 같은 모양인가."""
        with self.driver.session() as s:
            graph_ids = {r["id"] for r in s.run("MATCH (a:Accident) RETURN a.case_id AS id").data()}
        return set(self.case_ids) == graph_ids

    # ---- 바꿔 끼우는 부품 ----
    def embed(self, text: str) -> np.ndarray:
        if self._embed_fn is None:
            hub = Path(os.environ.get("HF_HUB_CACHE") or Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub")
            if list((hub / "models--BAAI--bge-m3").glob("snapshots/*/config.json")):
                os.environ["HF_HUB_OFFLINE"] = "1"
                os.environ["TRANSFORMERS_OFFLINE"] = "1"
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer("BAAI/bge-m3")
            self._embed_fn = lambda t: model.encode(t, normalize_embeddings=True)
        return np.asarray(self._embed_fn(text), dtype=np.float32)

    @property
    def llm(self):
        if self._llm is None:
            from langchain_openai import ChatOpenAI
            self._llm = ChatOpenAI(model=os.environ.get("SIF_LLM_MODEL", "gpt-6-luna"), reasoning_effort="none", temperature=0)
        return self._llm

    def _chain(self, system: str, human: str = "{question}"):
        from langchain_core.output_parsers import StrOutputParser
        from langchain_core.prompts import ChatPromptTemplate
        return ChatPromptTemplate.from_messages([("system", system), ("human", human)]) | self.llm | StrOutputParser()

    def run(self, query: str, **params) -> list[dict]:
        with self.driver.session() as session:
            return session.run(query, **params).data()

    # ---- 12 · 기준 벡터 RAG ----
    def doc_of(self, case_id: str, **extra) -> dict:
        r = self.cases.loc[case_id]
        factor = self.factors.loc[r["factor_id"]]
        agent = r["agent_name"] if isinstance(r["agent_name"], str) else "분류 불가"
        risk = factor["core_est"] if isinstance(factor["core_est"], str) else (factor["text"] if factor["is_other"] != "True" else "기타 분류")
        label = f"{r['industry_name']} · {agent} · {risk}"
        text = f"[{case_id} · {label} · 결과(추정) {r['outcome_est']}] {r['overview']}"
        return {"chunk_id": case_id, "text": text, "label": label, "source": "vector", **extra}

    def find_chunk_ids(self, question: str, k: int = 4) -> list[str]:
        """벡터 창고: 질문 → 번호표(case_id) k개."""
        sims = self.emb @ self.embed(question)
        return [self.case_ids[i] for i in np.argsort(-sims)[:k]]

    def retrieve(self, question: str, k: int = 4) -> list[dict]:
        return [self.doc_of(c) for c in self.find_chunk_ids(question, k)]

    def fetch_chunks(self, ids: list[str]) -> list[dict]:
        """번호표 목록 → 글. 넘긴 순서를 지킨다(13-2: 가져온 순서가 섞이면 순위가 틀어진다)."""
        return [self.doc_of(c) for c in ids]

    def generate(self, question: str, docs: list[dict]) -> str:
        if not docs:                                                  # 근거가 없으면 LLM에게 묻지 않는다 — 지어낼 수 있다
            return "근거에서 찾지 못했습니다."
        context = "\n\n".join(d["text"] for d in docs)
        return self._chain(SYSTEM_ANSWER).invoke({"context": context, "question": question})

    def ask_rag(self, question: str, k: int = 4) -> tuple[str, list[dict]]:
        docs = self.retrieve(question, k)
        return self.generate(question, docs), docs

    # ---- 13 · 벡터로 진입 → 그래프로 확장 ----
    EXPAND = """
MATCH (seed:Accident) WHERE seed.case_id IN $ids                                  // ① ← 출발 사례
MATCH (seed)-[:HAS_RISK|INVOLVES]->(n)<-[:HAS_RISK|INVOLVES]-(a:Accident)         // ② ← 같은 위험요인 · 같은 기인물로 이어진 이웃
WHERE NOT a.case_id IN $ids                                                       // ③ ← 이미 찾은 출발 사례는 뺀다
  AND NOT (n:RiskFactor AND coalesce(n.is_other, false))                          // ④ ← '기타 분류'는 같은 요인이 아니다(null을 false로 — Agent에는 is_other가 없다)
RETURN a.case_id AS case_id, count(DISTINCT n) AS links, count(DISTINCT seed) AS seeds
ORDER BY links DESC, seeds DESC, case_id
LIMIT $pool
"""

    def expand(self, ids: list[str], limit: int = 5, pool: int = 200, question: str | None = None) -> list[dict]:
        """그래프 창고: 번호표 → 이웃 번호표 → 글. 같은 점수(links·seeds)끼리는 질문과 가까운 순(question을 줄 때)."""
        rows = self.run(self.EXPAND, ids=ids, pool=pool)
        if not rows:
            return []
        if question is not None:
            qv = self.embed(question)
            for r in rows:
                r["sim"] = float(self.emb[self.row_of[r["case_id"]]] @ qv)
            rows.sort(key=lambda r: (-r["links"], -r["seeds"], -r["sim"]))
        docs = self.fetch_chunks([r["case_id"] for r in rows[:limit]])
        for d, r in zip(docs, rows[:limit]):
            d["source"], d["links"] = "graph", r["links"]
        return docs

    def graph_expand(self, question: str, k: int = 4, limit: int = 5) -> list[dict]:
        return self.expand(self.find_chunk_ids(question, k), limit=limit, question=question)

    def hybrid(self, question: str, k: int = 4, top: int = 5) -> list[dict]:
        """벡터 심사위원 + 그래프 심사위원을 RRF로 합친 위 top개(13-3)."""
        return fuse([self.retrieve(question, k), self.graph_expand(question, k)])[:top]

    # ---- 14 · Text2Cypher ----
    @property
    def schema(self) -> str:
        if self._schema is None:
            self._schema = graph_schema(self.driver)
        return self._schema

    def generate_cypher(self, question: str, schema: str | None = None, examples: str | None = None) -> str:
        schema = self.schema if schema is None else schema
        examples = self._examples if examples is None else examples
        text = self._chain(SYSTEM_T2C).invoke({"schema": schema, "examples": examples, "question": question})
        return text.replace("```cypher", "").replace("```", "").strip()

    def explain_check(self, cypher: str) -> str | None:
        """맞춤법 검사(14-3) — 통과하면 None, 반려하면 까닭."""
        from neo4j.exceptions import CypherSyntaxError
        try:
            with self.driver.session() as session:
                summary = session.run("EXPLAIN " + cypher).consume()
        except CypherSyntaxError as e:
            return e.message
        for status in summary.gql_status_objects:
            if status.is_notification and status.classification == "UNRECOGNIZED":
                return status.status_description
        return None

    def run_readonly(self, cypher: str) -> list[dict]:
        """열람실(14-4) — 읽기 전용 세션에서 10초까지만."""
        from neo4j import READ_ACCESS, Query
        with self.driver.session(default_access_mode=READ_ACCESS) as session:
            return session.run(Query(cypher, timeout=10)).data()

    def text2cypher(self, question: str, max_tries: int = 3) -> dict:
        request = question
        cypher = ""
        for attempt in range(max_tries):
            cypher = self.generate_cypher(request)
            error = self.explain_check(cypher)
            if error is None:
                return {"cypher": cypher, "docs": to_docs(self.run_readonly(cypher))}
            print(f"[{attempt + 1}번째 반려] {error}")
            request = f"{question}\n\n[반려된 쿼리]\n{cypher}\n[오류]\n{error}"
        return {"cypher": cypher, "docs": []}

    # ---- 15 · 커뮤니티 요약과 전역 검색(map-reduce) ----
    # SIF에는 GDS로 편성한 community 값이 없다 → 업종 대분류 8개를 '무리'로 쓴다(스키마의 Industry 노드 그대로).
    def community_ids(self) -> list[str]:
        return [r["cid"] for r in self.run("MATCH (i:Industry) RETURN i.industry_name AS cid ORDER BY cid")]

    def community_facts(self, cid: str) -> dict:
        """무리 하나의 재료 — 그래프에 묻는다(확정값). 요약 글은 LLM이 쓰지만 재료의 숫자는 늘 같다."""
        head = self.run("MATCH (:Industry {industry_name: $c})<-[:IN_INDUSTRY]-(a:Accident) "
                        "RETURN count(a) AS n, count(CASE WHEN a.outcome_est = '사망' THEN 1 END) AS deaths, "
                        "count(CASE WHEN a.outcome_est = '부상' THEN 1 END) AS injured, "
                        "count(CASE WHEN a.is_fall_est THEN 1 END) AS falls", c=cid)[0]
        risks = self.run("MATCH (:Industry {industry_name: $c})<-[:IN_INDUSTRY]-(a:Accident)-[:HAS_RISK]->(f:RiskFactor {is_other: false}) "
                         "RETURN coalesce(f.core_est, f.text) AS risk, count(a) AS n ORDER BY n DESC, risk", c=cid)   # 『』 없는 요인 2개는 core_est가 비어 text를 쓴다
        agents = self.run("MATCH (:Industry {industry_name: $c})<-[:IN_INDUSTRY]-(a:Accident)-[:INVOLVES]->(g:Agent) "
                          "RETURN g.agent_name AS agent, count(a) AS n ORDER BY n DESC, agent", c=cid)
        return {"head": head, "risks": risks, "agents": agents}

    @staticmethod
    def facts_text(cid: str, facts: dict, top: int = 8) -> str:
        h = facts["head"]
        lines = [f"[무리 {cid}] 사례 {h['n']}건 · 사망(추정) {h['deaths']} · 부상(추정) {h['injured']} · 추락(추정) {h['falls']}"]
        for key, name, col in [("risks", "위험요인", "risk"), ("agents", "기인물", "agent")]:
            rows = facts[key]
            cut = f"상위 {top}개, 전체 {len(rows)}종" if len(rows) > top else f"전체 {len(rows)}종"
            body = " · ".join(f"{r[col]} {r['n']}" for r in rows[:top]) or "없음"
            lines.append(f"{name}({cut}, 사례 수): {body}")
        return "\n".join(lines)

    def summarize_community(self, cid: str, question: str, top: int = 8) -> str:
        facts = self.community_facts(cid)                                         # ① 재료 — 그래프(확정값)
        return self._chain(MAP_SYSTEM, "[질문]\n{question}\n\n[무리 자료]\n{facts}").invoke(
            {"question": question, "facts": self.facts_text(cid, facts, top)})    # ② 반장 보고서 — LLM(예시)

    def summarize_cached(self, cid: str, question: str, top: int = 8) -> str:
        """같은 (무리, 질문)이면 보고서를 다시 쓰지 않는다 — 두 번째 전역 검색부터 LLM을 부르지 않는다."""
        key = (cid, question, top)
        if key not in self.cache:
            self.cache[key] = self.summarize_community(cid, question, top)
        return self.cache[key]

    def global_search(self, question: str, top: int = 8) -> list[dict]:
        """map — 무리마다 반장 보고서를 받아 docs로 모은다(보고서 하나 = 문서 하나, chunk_id는 None)."""
        return [{"text": self.summarize_cached(cid, question, top), "chunk_id": None, "source": "global",
                 "community": cid, "label": f"{cid} 무리 보고서"} for cid in self.community_ids()]

    def reduce_reports(self, question: str, docs: list[dict]) -> str:
        """reduce — 보고서를 이름표와 함께 한 프롬프트에 넣어 전체 요약을 쓴다. docs를 그냥 join하면 TypeError(사전이라서)."""
        reports = "\n\n".join(f"[무리 {d['community']}] {d['text']}" for d in docs)
        return self._chain(REDUCE_SYSTEM, "[질문]\n{question}\n\n[반장 보고서]\n{reports}").invoke(
            {"question": question, "reports": reports})

    def global_answer(self, question: str) -> str:
        return self.reduce_reports(question, self.global_search(question))        # map → reduce

    def tally(self, top: int | None = None, key: str = "risks") -> list[tuple[str, int]]:
        """전체 요약을 숫자로 검산 — 무리마다 올라온 (이름, 사례 수)를 더한다. top이면 반장이 위 top개만 적어 올린 경우."""
        total: dict[str, int] = {}
        col = "risk" if key == "risks" else "agent"
        for cid in self.community_ids():
            rows = self.community_facts(cid)[key]
            for r in (rows[:top] if top else rows):
                total[r[col]] = total.get(r[col], 0) + r["n"]
        return sorted(total.items(), key=lambda kv: (-kv[1], kv[0]))

    # ---- 12-3 · 질문 유형 분류 ----
    def classify(self, question: str) -> str:
        """LLM으로 분류하되, 넷 중 하나가 아니면 규칙 분류로 돌아간다."""
        try:
            word = self._chain(SYSTEM_CLASSIFY).invoke({"question": question}).strip().lower()
        except Exception:
            return rule_classify(question)
        return word if word in QTYPE_NAMES else rule_classify(question)

    # ---- 한 번에 ----
    def search(self, question: str, qtype: str | None = None) -> tuple[str, str, list[dict]]:
        qtype = qtype or self.classify(question)
        fn = ROUTES[qtype]
        docs = self.text2cypher(question)["docs"] if fn == "text2cypher" else getattr(self, fn)(question)
        return qtype, fn, docs

    def answer(self, question: str, qtype: str | None = None) -> dict:
        qtype, fn, docs = self.search(question, qtype)
        ans = self.reduce_reports(question, docs) if fn == "global_search" else self.generate(question, docs)
        return {"qtype": qtype, "route": fn, "docs": docs, "answer": ans, "notes": notes(docs)}
