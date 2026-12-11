"""11_SIF_Neo4j_적재_분석.ipynb (v3 — 역량 질문 5개 · 스키마 v2) 를 만드는 스크립트.
셀 내용은 강의 노트북 08·09·10 코드를 재사용한다.

python build_notebook.py  →  같은 폴더에 노트북 생성
"""
import nbformat as nbf

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# 11 · 산업재해(SIF) 사례 지식그래프 — Neo4j 적재와 역량 질문 5개

`sif_raw.json`(산업재해 사례 2,144건)을 전처리 v2의 CSV 4개(`preprocess/out/`)로 Neo4j에 적재하고, 설계(`sif_design/`)의 역량 질문 5개에 답합니다.

| CQ | 질문 |
|---|---|
| 1 | 제조업에서 가장 자주 사망으로 이어진 위험 요인은? |
| 2 | 사고의 원인이 되는 물체(기인물) 상위 3개는? |
| 3 | 같은 위험요인이 여러 업종에 걸쳐 나타나는 것은? |
| 4 | 사망으로 이어지지 않은 추락 사고들 중에서 가장 높이서 떨어진 경우가 몇 m인가? |
| 5 | 제조업과 비제조업 사고의 사망률 차이는? |

**그래프 모델 — 스키마 v2** (질문에 필요한 것만 남긴 4라벨·3관계, 프로퍼티 이름 = CSV 칸 이름)
```
(:Industry {industry_name, is_manufacturing})            대분류 8
      ↑ IN_INDUSTRY
(:Accident {case_id, overview, outcome_est, is_fall_est, height_m_est, height_rule})   2,144
      ↓ INVOLVES                       ↓ HAS_RISK
(:Agent {agent_name}) 기인물 유형 62    (:RiskFactor {factor_id, text, core_est, is_other}) 115
```

코드는 강의 노트북을 그대로 가져와 썼습니다 — 셀마다 출처를 적었습니다.

| 단계 | 가져온 곳 |
|---|---|
| 접속·`run()`·`show()`·`write()` 도우미 | 08 셀 3·9·21 |
| `to_rows()`, 고유 제약, `UNWIND $rows` + `MERGE` 배치 적재, 관계는 양 끝 `MATCH` 후 `MERGE` | 08 셀 28·46·48·52·53 |
| 집계·`collect()`, `WITH … WHERE`, `COUNT {}` 서브쿼리, `PROFILE` | 09 셀 25·26·34·37 |
| `apoc.meta.stats`, `CALL {} IN TRANSACTIONS` | 10 셀 8·11 |

**실행 전제** — APOC가 올라간 Neo4j 5.x(강의 `_env/docker-compose.yaml`의 `db-neo4j`)와 `.env`의 `NEO4J_PASSWORD`. 프로젝트 루트(`/mnt/project-files`)에서 엽니다. 이번 질문에는 GDS가 필요 없습니다.
""")

md("## 0. 준비 — 접속과 도우미 (08 셀 3·9·21 그대로)")
code('''
# 실행 전제: db-neo4j 컨테이너(강의 docker-compose) — 08 셀 3과 같은 접속
import os
import time
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()
driver = GraphDatabase.driver(os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
                              auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
for attempt in range(60):                      # ← 첫 기동은 조금 걸린다 — 60초까지 기다린다
    try:
        driver.verify_connectivity()
        break
    except Exception:
        time.sleep(1)
driver.verify_connectivity()
print("neo4j 연결 완료")
''')
code('''
# 08 셀 9·21 — 읽기 도우미 run()·show(), 쓰기 도우미 write()
def run(query: str, **params) -> list[dict]:
    with driver.session() as session:
        return session.run(query, **params).data()       # ← 결과를 사전 리스트로 받는다

def show(rows, limit: int | None = None) -> None:
    for row in rows[:limit] if limit else rows:
        print(row)
    print(f"— {len(rows)}줄")

def write(query: str, **params) -> None:
    with driver.session() as session:
        summary = session.run(query, **params).consume()   # ← 결과 행 대신 실행 요약을 받는다
    c = summary.counters
    print(f"노드 +{c.nodes_created} · 관계 +{c.relationships_created} · 라벨 +{c.labels_added} · 속성 {c.properties_set}")

show(run("RETURN apoc.version() AS apoc"))   # 10 셀 7 — 플러그인 확인
''')

md("## 1. 추출·변환 — 전처리 CSV를 판다스로 읽어 상자(행 목록)로 (08 셀 44·46)")
code('''
import pandas as pd

CSV_DIR = os.environ.get("SIF_CSV_DIR", "preprocess/out")   # ← 전처리 결과 폴더(프로젝트 파일 기준)

def read_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(f"{CSV_DIR}/{name}.csv", encoding="utf-8-sig", dtype=str)   # BOM 포함 UTF-8

def to_rows(df: pd.DataFrame) -> list[dict]:          # 08 셀 46 그대로
    clean = df.astype(object).where(df.notna(), None)    # ← 빈 칸(NaN)은 None으로 — Neo4j에서 '프로퍼티 없음'
    return clean.to_dict("records")

cases      = read_csv("cases")
industries = read_csv("industries")
agents     = read_csv("agents")
factors    = read_csv("factors")
for name, df in [("cases", cases), ("industries", industries), ("agents", agents), ("factors", factors)]:
    print(f"{name:<11} {len(df):>5}줄  칸 {list(df.columns)}")
''')
code('''
# 숫자·참거짓 칸은 글자로 읽었으니 형을 맞춘다 (08 셀 14 '바꿔 보기' — "True"와 true는 다르다)
def to_float(s): return None if s is None or pd.isna(s) else float(s)
def to_bool(s):  return None if s is None or pd.isna(s) else str(s).strip().lower() == "true"

case_rows = to_rows(cases)
for r in case_rows:
    r["is_fall_est"], r["height_m_est"] = to_bool(r["is_fall_est"]), to_float(r["height_m_est"])
industry_rows = to_rows(industries)
for r in industry_rows:
    r["is_manufacturing"] = to_bool(r["is_manufacturing"])
factor_rows = to_rows(factors)
for r in factor_rows:
    r["is_other"] = to_bool(r["is_other"])
print({k: v for k, v in case_rows[0].items() if k != "overview"})
''')

md("## 2. 적재 — 고유 제약부터, 그다음 `UNWIND $rows` + `MERGE` (08 셀 28·48·52·53)")
code('''
# 다시 실행해도 같은 그래프가 되도록 비우고 시작한다 (08 셀 19). 큰 그래프는 CALL {} IN TRANSACTIONS로 나눠 지운다 (10 셀 11)
run("""
MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS
""")
# 예전 제약·인덱스도 지운다 (08 셀 19 drop_constraints와 같은 일) — v1 그래프의 옛 제약이 남지 않게
for r in run("SHOW CONSTRAINTS YIELD name RETURN name"):
    run(f"DROP CONSTRAINT {r['name']}")
for r in run("SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP' RETURN name"):
    run(f"DROP INDEX {r['name']}")

# 설계 노트북이 만든 sif_schema.cypher(고유 제약 4 + 인덱스 2)를 한 문장씩 실행 (08 셀 28과 같은 CREATE CONSTRAINT)
SCHEMA_FILE = os.environ.get("SIF_SCHEMA", "sif_design/sif_schema.cypher")
statements = []
for stmt in open(SCHEMA_FILE, encoding="utf-8").read().split(";"):
    lines = [l for l in stmt.splitlines() if l.strip() and not l.strip().startswith("//")]
    if lines:
        statements.append("\\n".join(lines))
for stmt in statements:
    run(stmt)
run("CALL db.awaitIndexes()")
print(f"스키마 문장 {len(statements)}개 실행")
show(run("SHOW CONSTRAINTS YIELD name, labelsOrTypes, properties RETURN name, labelsOrTypes, properties ORDER BY name"))
''')
code('''
# 분류 노드 셋 — 키 하나로 MERGE, 나머지는 SET (08 셀 48·52)
write("""
UNWIND $rows AS row
MERGE (i:Industry {industry_name: row.industry_name})
SET i.is_manufacturing = row.is_manufacturing          // CQ5 '제조업과 비제조업'
""", rows=industry_rows)

write("UNWIND $rows AS row MERGE (:Agent {agent_name: row.agent_name})", rows=to_rows(agents))

write("""
UNWIND $rows AS row
MERGE (f:RiskFactor {factor_id: row.factor_id})
SET f.text = row.text, f.core_est = row.core_est, f.is_other = row.is_other
""", rows=factor_rows)
''')
code('''
# 사고 노드 — 2,144건을 한 상자로 (08 셀 58: 한 줄씩보다 상자째가 빠르다)
write("""
UNWIND $rows AS row
MERGE (a:Accident {case_id: row.case_id})
SET a.overview = row.overview, a.outcome_est = row.outcome_est,
    a.is_fall_est = row.is_fall_est, a.height_m_est = row.height_m_est, a.height_rule = row.height_rule
""", rows=case_rows)

# 사고에서 나가는 선 — 양 끝을 먼저 찾고 선만 MERGE (08 셀 53). 값이 비면 MATCH가 그 줄을 건너뛴다
write("""
UNWIND $rows AS row
MATCH (a:Accident {case_id: row.case_id})
MATCH (i:Industry {industry_name: row.industry_name})
MERGE (a)-[:IN_INDUSTRY]->(i)
""", rows=case_rows)
write("""
UNWIND $rows AS row
MATCH (a:Accident {case_id: row.case_id})
MATCH (g:Agent {agent_name: row.agent_name})        // ← '분류 불가'(297건)는 agent_name이 비어 선이 없다
MERGE (a)-[:INVOLVES]->(g)
""", rows=case_rows)
write("""
UNWIND $rows AS row
MATCH (a:Accident {case_id: row.case_id})
MATCH (f:RiskFactor {factor_id: row.factor_id})
MERGE (a)-[:HAS_RISK]->(f)
""", rows=case_rows)
''')
code('''
# 적재 확인 — apoc.meta.stats (10 셀 8)
row = run("""
CALL apoc.meta.stats()
YIELD labels, relTypesCount
RETURN labels, relTypesCount
""")[0]
for label, n in sorted(row["labels"].items()):
    print(f"라벨 {label:<11} {n:>5}개")
for rtype, n in sorted(row["relTypesCount"].items()):
    print(f"관계 {rtype:<14} {n:>5}개")
''')
code('''
# 기대값과 맞춰 보기 — CSV 줄 수와 그래프 수가 같아야 한다
expect = {"Accident": len(cases), "Industry": len(industries), "Agent": len(agents), "RiskFactor": len(factors)}
for label, n in expect.items():
    got = run(f"MATCH (n:{label}) RETURN count(n) AS n")[0]["n"]
    print(f"{'✅' if got == n else '❌'} {label:<11} CSV {n:>5} · 그래프 {got:>5}")
rels = {"IN_INDUSTRY": cases["industry_name"].notna().sum(),
        "INVOLVES": cases["agent_name"].notna().sum(),
        "HAS_RISK": cases["factor_id"].notna().sum()}
for rtype, n in rels.items():
    got = run(f"MATCH ()-[r:{rtype}]->() RETURN count(r) AS n")[0]["n"]
    print(f"{'✅' if got == n else '❌'} {rtype:<11} CSV {n:>5} · 그래프 {got:>5}")
''')

md("""
## 3. 역량 질문 5개 — `sif_design/sif_cq.cypher`를 그대로 실행

설계 노트북이 쓴 질의 파일을 한 덩어리씩 돌립니다(제목은 `//` 줄).
""")
code('''
CQ_FILE = os.environ.get("SIF_CQ", "sif_design/sif_cq.cypher")
blocks = [b.strip() for b in open(CQ_FILE, encoding="utf-8").read().split(";") if b.strip()]
answers = {}
for block in blocks:
    title = [l for l in block.splitlines() if l.startswith("//")][0][3:]
    query = "\\n".join(l for l in block.splitlines() if not l.startswith("//"))
    answers[title.split()[0]] = rows = run(query)
    print(f"\\n■ {title}")
    for r in rows:
        print({k: (v[:70] + "…" if isinstance(v, str) and len(v) > 70 else v) for k, v in r.items()})
''')

md("""
## 4. 하나씩 더 보기

### CQ1 — '기타 분류'를 빼는 이유
'기타 분류' 위험요인 15종은 사례마다 괄호 안 내용이 다른 잡동사니 칸입니다. 빼지 않으면 어떻게 되는지 나란히 봅니다.
""")
code('''
show(run("""
MATCH (:Industry {industry_name:'제조업'})<-[:IN_INDUSTRY]-(a:Accident {outcome_est:'사망'})-[:HAS_RISK]->(f:RiskFactor)
RETURN f.factor_id AS id, f.is_other AS 기타, left(coalesce(f.core_est, f.text), 40) AS 위험요인, count(a) AS 사망
ORDER BY 사망 DESC LIMIT 5
"""))
# 제조업 사망 사고 전체 중 1위 위험요인이 차지하는 몫
show(run("""
MATCH (:Industry {industry_name:'제조업'})<-[:IN_INDUSTRY]-(a:Accident {outcome_est:'사망'})
WITH count(a) AS total
MATCH (:Industry {industry_name:'제조업'})<-[:IN_INDUSTRY]-(a:Accident {outcome_est:'사망'})-[:HAS_RISK]->(:RiskFactor {factor_id:'F0004'})
RETURN total AS 제조업_사망, count(a) AS F0004, round(100.0 * count(a) / total, 1) AS 비율
"""))
''')

md("### CQ2 — 사고 원인 물체: '분류 불가'는 몇 건이 빠졌나, 1~3위는 몇 %인가")
code('''
show(run("""
MATCH (a:Accident)
WITH count(a) AS total, COUNT { (x:Accident) WHERE NOT (x)-[:INVOLVES]->() } AS unknown
MATCH (g:Agent)<-[:INVOLVES]-(a:Accident)
WITH total, unknown, g, count(a) AS n
ORDER BY n DESC LIMIT 5
RETURN g.agent_name AS 기인물, n AS 사고, round(100.0 * n / total, 1) AS 전체대비, unknown AS 분류불가
"""))
''')

md("### CQ3 — 위험요인 하나가 몇 개 업종에 걸쳐 있나 (분포) — 09 셀 25 '세고 → 다시 세기'")
code('''
show(run("""
MATCH (f:RiskFactor {is_other:false})<-[:HAS_RISK]-(:Accident)-[:IN_INDUSTRY]->(i:Industry)
WITH f, count(DISTINCT i) AS 업종수
RETURN 업종수, count(f) AS 위험요인수
ORDER BY 업종수 DESC
"""))
''')

md("""
### CQ4 — 답은 추정값이니 원문으로 확인
높이는 개요 문장에서 규칙으로 뽑은 값입니다(`height_rule`에 어떤 표현에서 나왔는지 남겨 둠). 상위 사례의 원문을 그대로 읽어 봅니다.
""")
code('''
for title in ["CQ4", "CQ4-b"]:
    print(f"■ {title}")
    for r in answers[title]:
        print(f"  {r['case_id']} {r['height_m']}m [{r.get('outcome', '부상')}]\\n    {r['overview']}")
''')
code('''
# 추락 사고 결과의 구성 — '사망 아님'을 어떻게 읽느냐에 따라 모집단이 달라진다
show(run("""
MATCH (a:Accident {is_fall_est:true})
RETURN a.outcome_est AS 결과, count(a) AS 추락사고, count(a.height_m_est) AS 높이있음, max(a.height_m_est) AS 최고높이
ORDER BY 추락사고 DESC
"""))
''')
code('''
# 09 셀 37 — PROFILE로 인덱스(accident_fall) 사용 확인
with driver.session() as session:
    result = session.run("PROFILE MATCH (a:Accident {is_fall_est:true, outcome_est:'부상'}) RETURN max(a.height_m_est) AS h")
    print(result.data())
    plan = result.consume().profile
def ops(p):
    return [p["operatorType"]] + [o for c in p.get("children", []) for o in ops(c)]
print("연산자:", ops(plan))
''')

md("### CQ5 — 비제조업을 업종별로 풀어 보기 (`COUNT {}` 서브쿼리, 09 셀 34)")
code('''
show(run("""
MATCH (i:Industry)
WITH i, COUNT { (i)<-[:IN_INDUSTRY]-(:Accident) } AS n,
        COUNT { (i)<-[:IN_INDUSTRY]-(:Accident {outcome_est:'사망'}) } AS deaths
RETURN i.industry_name AS 업종, i.is_manufacturing AS 제조업, n AS 사고, deaths AS 사망,
       round(100.0 * deaths / n, 1) AS 사망률
ORDER BY 사고 DESC
"""))
''')

code('''
# 사고 결과의 구성 — 결과 '불명'(사망도 부상도 안 적힘)이 어느 쪽에 몰려 있나
show(run("""
MATCH (a:Accident)-[:IN_INDUSTRY]->(i:Industry)
RETURN CASE WHEN i.is_manufacturing THEN '제조업' ELSE '비제조업' END AS 구분,
       count(CASE WHEN a.outcome_est = '사망' THEN 1 END) AS 사망,
       count(CASE WHEN a.outcome_est = '부상' THEN 1 END) AS 부상,
       count(CASE WHEN a.outcome_est = '불명' THEN 1 END) AS 불명
ORDER BY 구분 DESC
"""))
print("CQ5   (불명 포함):", answers["CQ5"][0])
print("CQ5-b (불명 제외):", answers["CQ5-b"][0])
''')
md("""
'불명' 247건 중 238건이 제조업입니다. 불명을 '사망 아님'으로 세면 차이가 20.1%p, 빼고 세면 5.0%p로 줄어듭니다.
이 자료는 중대재해 사례집이라 비제조업은 거의 사망 사례만 실려 있고, 제조업에는 결과를 적지 않은 사례가 많습니다 — 사망률 차이는 **자료에 실린 사례 기준**으로 읽어야 합니다.
""")

md("## 5. CSV로 미리 센 값(설계 노트북 마지막 셀)과 그래프 답이 같은가")
code('''
fatal = cases["outcome_est"] == "사망"
is_other = cases["factor_id"].map(factors.set_index("factor_id")["is_other"]) == "True"
mfg = cases["industry_name"] == "제조업"
fall = (cases["is_fall_est"] == "True") & cases["height_m_est"].notna()
h = cases["height_m_est"].astype(float)
checks = {
    "CQ1 1위 사망 건수": (answers["CQ1"][0]["deaths"],
                     int(cases[mfg & fatal & ~is_other]["factor_id"].value_counts().iloc[0])),
    "CQ2 1위 사고 건수": (answers["CQ2"][0]["cases"], int(cases["agent_name"].value_counts().iloc[0])),
    "CQ3 최다 업종 수": (answers["CQ3"][0]["industries"],
                    int(cases[~is_other].groupby("factor_id")["industry_name"].nunique().max())),
    "CQ4 엄격 최고 m": (answers["CQ4"][0]["height_m"], float(h[fall & (cases["outcome_est"] == "부상")].max())),
    "CQ4 느슨 최고 m": (answers["CQ4-b"][0]["height_m"], float(h[fall & ~fatal].max())),
    "CQ5 차이 %p": (answers["CQ5"][0]["gap_pp"], round(100 * fatal[~mfg].mean() - 100 * fatal[mfg].mean(), 1)),
}
for name, (graph, csv_) in checks.items():
    print(f"{'✅' if graph == csv_ else '❌'} {name:<14} 그래프 {graph} · CSV {csv_}")
''')

nb = nbf.v4.new_notebook()
nb.cells = cells
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
nbf.write(nb, "11_SIF_Neo4j_적재_분석.ipynb")
print("작성 완료:", len(cells), "셀")
