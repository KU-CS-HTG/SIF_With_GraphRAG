"""11_재해온톨로지_스키마설계.ipynb (v2 — 역량 질문 5개) 를 만드는 스크립트. sif_design 폴더에서 python build_notebook.py"""
import nbformat as nbf
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# 11 · 산업재해 사례(SIF) 온톨로지와 Neo4j 스키마 v2 — 역량 질문 5개에서 출발

> 강의 노트북 **05(도메인 온톨로지 설계)** 의 순서 그대로 — **역량 질문 → 포스트잇 → 지난 설계(v1)에 대 보기 → 뺄 것·더할 것 → 클래스냐 값이냐 → 도메인·레인지 → coverage** — 를 따라가고,
> 끝에서 **04(SPARQL)** 로 설계가 실제로 답을 내는지 보고, **07(그래프 스키마 매핑)** 으로 Neo4j 스키마를 만듭니다.
>
> v1은 질문 7개(소분류·대책·작업 상황·근거 청크 등)에 맞춘 설계였습니다. 이번에는 질문이 5개로 바뀌었으니, **질문에 필요 없는 것은 빼고 질문에 필요한데 없던 것은 더합니다.**
> 도우미는 v1과 같은 `kg_helpers.py`(강의 `_check.py`의 이름을 그대로 다시 적은 것)입니다. Neo4j 없이 돕니다 — 필요한 패키지 `rdflib`, `owlrl`, `pandas`.
""")
code('''
# 준비 — 05 셀 4와 같은 자리
import csv, json
from collections import Counter
from pathlib import Path

import pandas as pd
from rdflib import RDF, Graph, Literal, Namespace, XSD
from kg_helpers import (PREFIX_BLOCK, KG, cq_lint, class_diagram, coverage, infer, load_ontology,
                        read_turtle, schema_from_ontology, mapping_table, short, snake)

ROOT = Path("..")                                            # /mnt/project-files
RAW = ROOT / "uploads/hearth/21431330-f4bd-467e-b49c-2d212a848a93"   # sif_raw.json
OUT = ROOT / "preprocess/out"                               # 전처리 v2의 CSV
V1 = ROOT / "sif_design_v1/sif_ontology.ttl"                # 지난 설계 — 무엇을 뺄지 대 볼 기준
rows = json.loads(RAW.read_text(encoding="utf-8"))
print(f"레코드 {len(rows)}건")
''')

md("""
## 📦 5-1 · 역량 질문 — 받은 질문 그대로 `cq_lint`에 넣기 (05 셀 6)

05에서 "건축주의 용도 요구서"라고 부른 것 — 그래프가 답해야 할 질문입니다. 받은 다섯 개를 글자 그대로 넣어 봅니다.
""")
code('''
cqs_raw = [
    ("CQ1", "제조업에서 가장 자주 사망으로 이어진 위험 요인은?"),
    ("CQ2", "사고의 원인이 되는 물체 상위 3개는?"),
    ("CQ3", "같은 위험요인이 여러 업종에 걸쳐 나타나는 것은?"),
    ("CQ4", "사망으로 이어지지 않은 추락 사고들 중에서 가장 높이서 떨어진 경우가 몇 m인가?"),
    ("CQ5", "제조업과 비제조업 사고의 사망률 차이는?"),
]
problems = cq_lint(cqs_raw)
''')
md("""
CQ3·CQ5는 **답의 모양**(이름 목록인지, 숫자인지)이 질문에 드러나지 않아 걸립니다. 05 셀 7에서 "지배구조는?"을 "직접 지배하는 회사는 몇 곳인가?"로 고친 것처럼, 뜻은 그대로 두고 답이 이름·숫자로 나오게 다듬습니다.
'업종'은 데이터의 **대분류**(8개)로 읽었습니다 — CQ5의 '제조업'이 대분류 이름이기 때문입니다.
""")
code('''
cqs = [
    ("CQ1", "제조업에서 가장 자주 사망으로 이어진 위험 요인은?"),
    ("CQ2", "사고의 원인이 되는 물체(기인물) 상위 3개는?"),
    ("CQ3", "같은 위험요인이 여러 업종(대분류)에 걸쳐 나타나는 것은 무엇이고, 가장 많이 걸친 것은 몇 개 업종인가?"),
    ("CQ4", "사망으로 이어지지 않은 추락 사고들 중에서 가장 높이서 떨어진 경우가 몇 m인가?"),
    ("CQ5", "제조업과 비제조업 사고의 사망률은 각각 몇 %이고 차이는 몇 %p인가?"),
]
problems = cq_lint(cqs)
''')

md("""
## 📦 5-2 · 포스트잇 묶기 — 질문 다섯 개에서 명사·동사 뽑기 (05 셀 9)

질문에 **나온 말만** 붙입니다. '사고의 원인이 되는 물체'는 원본의 `orgtNm`(기인물) 칸입니다.
""")
code('''
kinds = {
    "클래스": ["재해 사례", "업종", "기인물(사고 원인 물체)", "위험 요인"],
    "인스턴스": ["제조업", "지게차", "F0004(설비를 정지시키지 않은 채 정비…)"],
    "관계": ["업종이다", "원인 물체가 관련된다", "위험 요인이 있다"],
    "값": ["사망으로 이어졌는가(CQ1·4·5)", "추락 사고인가(CQ4)", "몇 m에서 떨어졌나(CQ4)", "제조업인가(CQ5)"],
}
for kind, words in kinds.items():
    print(f"{kind:<5} {len(words)}장: {', '.join(words)}")
''')

md("""
## 📦 5-5 · coverage로 지난 설계(v1)에 대 보기 — 무엇을 빼고 무엇을 더할까 (05 셀 22)

05 셀 22의 `coverage`는 **CQ마다 필요한 이름이 설계에 다 있는지(❌ = 더할 것)**, 그리고 **어느 CQ에도 안 쓰인 이름(= 뺄 후보)** 을 함께 보여 줍니다.
먼저 CQ마다 필요한 이름을 적습니다. 키(case_id 등)와, 추정값을 원문으로 확인하는 데 쓰는 이름도 그 값을 쓰는 CQ에 넣었습니다.
""")
code('''
needs = {
    "CQ1": ["kg:Accident", "kg:inIndustry", "kg:Industry", "kg:industryName", "kg:outcomeEst",
            "kg:hasRisk", "kg:RiskFactor", "kg:factorId", "kg:coreEst", "kg:text", "kg:isOther"],
    "CQ2": ["kg:Accident", "kg:involves", "kg:Agent", "kg:agentName"],
    "CQ3": ["kg:RiskFactor", "kg:factorId", "kg:isOther", "kg:hasRisk", "kg:Accident", "kg:inIndustry", "kg:Industry", "kg:industryName"],
    "CQ4": ["kg:Accident", "kg:caseId", "kg:outcomeEst", "kg:isFallEst", "kg:heightMEst", "kg:heightRule", "kg:overview"],
    "CQ5": ["kg:Accident", "kg:inIndustry", "kg:Industry", "kg:isManufacturing", "kg:outcomeEst"],
}
v1, _ = load_ontology(V1)
print("■ v1 설계에 새 질문을 대 보면")
missing_v1, unused_v1 = coverage(v1, needs)
''')
md("""
**읽는 법**

- ❌ 줄의 이름이 **더할 것**입니다. 가장 중요한 것은 `kg:outcomeEst` — v1은 사망 여부를 참/거짓(`isFatalEst`)으로만 가졌는데, 이 값으로는 CQ4의 '사망으로 이어지지 않은'을 답할 수 없습니다(아래 📦 5-4에서 이유를 봅니다).
  `kg:isFallEst`(추락 여부)·`kg:isManufacturing`(제조업 여부)·`kg:heightRule`도 새로 필요합니다. `kg:agentName`·`kg:industryName`은 v1의 `typeName`·`name`을 CQ에 맞춰 이름만 바꾼 것입니다.
- '어느 CQ에도 안 쓰인 이름'이 **뺄 것**입니다. 클래스로 정리하면 아래와 같습니다.
""")
code('''
from rdflib import OWL
v1_classes = sorted(short(c) for c in v1.subjects(RDF.type, OWL.Class) if short(c).startswith("kg:"))
need_names = {n for ns in needs.values() for n in ns}
print("v1 클래스 중 새 CQ에 쓰이는 것 :", [c for c in v1_classes if c in need_names])
print("v1 클래스 중 뺄 것           :", [c for c in v1_classes if c not in need_names])
print(f"v1 이름 중 뺄 것 {len(unused_v1)}개 / 더할 것 {len({n for m in missing_v1.values() for n in m})}개")
''')
md("""
| v1에 있던 것 | v2 | 이유 |
|---|---|---|
| 업종 중·소분류 + `BROADER`(위아래) | **뺌** — 대분류 8개만 | CQ1·3·5의 '업종'·'제조업'은 대분류. 위아래를 탈 질문이 없다 |
| 기인물 세부 530종(`Agent`) + 유형(`AgentType`) | **하나로** — 유형 62종을 `Agent`로 | CQ2 '물체 상위 3개'는 지게차·크레인 같은 유형 수준. 세부로 세면 '지게차(카운터밸런스형)'처럼 갈라진다 |
| 작업 상황(`Situation`) · 대책·대책 유형(`Measure`·`MeasureType`) | **뺌** | 다섯 질문 어디에도 상황·대책이 안 나온다 |
| 사고 유형 12종(`AccidentType`) | **뺌** → 값 `is_fall_est` 하나 | CQ4가 묻는 유형은 '추락' 하나뿐 — 서랍보다 이름표(05 📦5-4) |
| 근거 문서·청크(`Document`·`Chunk`) | **뺌** → 개요 원문은 `overview` 값으로 | 출처를 묻는 질문(v1 CQ7)이 없어졌다. CQ4 확인용 원문만 남긴다 |
| 연·월(`year_est`·`month_est`) | **뺌** | 시간을 묻는 질문이 없다 |
| 사망 여부 참/거짓 | **바꿈** → `outcome_est` 사망/부상/불명 | CQ4 (아래) |
| — | **더함** `is_fall_est`, `height_rule`, `is_manufacturing` | CQ4·CQ5 |
""")

md("""
## 📦 5-4 · 클래스냐 값이냐 — 열마다 종류 수 세기 (05 셀 16)

남은 열만 셉니다. 값이 몇 종류뿐이고 이름·관계가 더 붙지 않는 것은 **값(이름표)**, 여러 사례가 함께 가리키고 질문에서 '어떤 것'으로 불리는 것은 **개체(노드)** 입니다.
""")
code('''
for col in ["sifLclsfNm", "orgtNm", "disasterFactor"]:
    values = Counter(r[col] for r in rows)
    print(f"{col:<16} {len(values):>5}종류   예: {[str(v)[:18] for v, _ in values.most_common(2)]}")
cases = pd.read_csv(OUT / "cases.csv", encoding="utf-8-sig")
for col in ["outcome_est", "is_fall_est"]:
    print(f"{col:<16} {cases[col].nunique():>5}종류   {cases[col].value_counts().to_dict()}")
# 판단
#  업종 대분류 8 · 기인물 유형 62 · 위험요인 115 → 여러 사례가 공유하고 질문의 답('어떤 업종/물체/요인')이 되는 개체
#  사고 결과 3 · 추락 여부 2 · 제조업 여부 2 → 서랍(FatalAccident·FallAccident·ManufacturingIndustry 클래스)이 아니라 이름표(값)
''')
md("""
### 왜 사망 여부를 참/거짓이 아니라 사망/부상/불명 세 값으로?

원본에는 결과 칸이 없어 개요 문장에서 판정합니다(추정). '사망' 낱말이 없다고 해서 사망하지 않았다는 뜻은 아닙니다 — 결과를 **아예 적지 않은** 사례가 많습니다.
CQ4의 '사망으로 이어지지 않은'을 v1처럼 `is_fatal_est = false`로 풀면 이런 사례가 섞여 답이 달라집니다.
""")
code('''
fall = cases[cases["is_fall_est"] & (cases["outcome_est"] != "사망")].sort_values("height_m_est", ascending=False)
for outcome in ["불명", "부상"]:
    print(f"■ 결과 '{outcome}'인 추락 중 가장 높은 2건")
    for _, r in fall[fall["outcome_est"] == outcome].head(2).iterrows():
        print(f"  {r.case_id} {r.height_m_est}m — …{r.overview[-80:]}")
''')
md("""
첫 묶음('불명')은 "떨어짐(약 20m)"으로 끝나 결과를 모릅니다. 둘째 묶음('부상')은 "부상"이 적혀 있어 사망이 아님이 확실합니다. 그래서 값을 셋으로 나누고, CQ4는 **엄격한 답(부상만)** 과 **느슨한 답(사망 언급 없음)** 을 나란히 냅니다.

## 📦 5-3 · 클래스 계층 — 설계도 v2 읽기 (05 셀 11)
""")
code('''
onto, ONTO_TEXT = load_ontology("sif_ontology.ttl")
print(f"트리플 {len(onto)}개 (v1 {len(v1)}개)")
diagram = class_diagram(onto)
''')
md("""
v2는 위아래가 없는 납작한 네 상자입니다. 질문이 위아래를 묻지 않으니 계층도 필요 없습니다.

## 📦 5-5 · 다시 잡기 — 도메인·레인지와 추론 (05 셀 19)

관계마다 앞뒤 클래스를 적어 두면, 사례에 `inIndustry`만 적어도 추론기가 '재해 사례'·'업종'임을 채웁니다.
""")
code('''
abox = """
@prefix acc: <https://example.org/kg/case/> .
@prefix ind: <https://example.org/kg/industry/> .
@prefix ag:  <https://example.org/kg/agent/> .
acc:SIF00194 kg:inIndustry ind:기타의사업 ; kg:involves ag:리프트 ;
    kg:outcomeEst "부상" ; kg:isFallEst true ; kg:heightMEst 7.8 .
"""
g = read_turtle(ONTO_TEXT + abox)
new = infer(g)
''')
code('''
# 같은 needs로 v2 설계를 다시 대 본다 — ❌가 없고, 안 쓰인 이름이 0개여야 '질문에 딱 맞는 설계'
missing, unused = coverage(onto, needs)
''')

md("""
## 📦 4-6 · SPARQL — CSV 전체를 RDF로 올려 CQ5를 설계만으로 답해 보기 (04 셀 23)

Neo4j로 가기 전에, 온톨로지의 이름(`kg:inIndustry`, `kg:isManufacturing`, `kg:outcomeEst`)만으로 질문이 풀리는지 확인합니다.
""")
code('''
IND, ACC = Namespace("https://example.org/kg/industry/"), Namespace("https://example.org/kg/case/")
data = Graph()
data.parse(data=ONTO_TEXT, format="turtle")
industries = pd.read_csv(OUT / "industries.csv", encoding="utf-8-sig")
for r in industries.itertuples():
    data.add((IND[r.industry_name], RDF.type, KG.Industry))
    data.add((IND[r.industry_name], KG.industryName, Literal(r.industry_name)))
    data.add((IND[r.industry_name], KG.isManufacturing, Literal(bool(r.is_manufacturing))))
for r in cases.itertuples():
    data.add((ACC[r.case_id], RDF.type, KG.Accident))
    data.add((ACC[r.case_id], KG.inIndustry, IND[r.industry_name]))
    data.add((ACC[r.case_id], KG.outcomeEst, Literal(r.outcome_est)))
print(f"트리플 {len(data)}개")
q = """
SELECT ?mfg (COUNT(?a) AS ?n) (SUM(IF(?o = "사망", 1, 0)) AS ?deaths) WHERE {
  ?a kg:inIndustry ?i ; kg:outcomeEst ?o .
  ?i kg:isManufacturing ?mfg .
} GROUP BY ?mfg
"""
rate = {}
for row in data.query(q, initNs={"kg": KG}):
    name = "제조업" if row.mfg.value else "비제조업"
    rate[name] = 100 * int(row.deaths) / int(row.n)
    print(f"{name:<5} 사고 {int(row.n):>5} · 사망 {int(row.deaths):>5} · 사망률 {rate[name]:.1f}%")
print(f"차이 {rate['비제조업'] - rate['제조업']:.1f}%p")
''')

md("""
## 📦 7-2 · 매핑 규칙 — 설계도 → 시공 도면 (07 셀 11·17)

클래스 → 라벨, 객체 속성 → 관계 `UPPER_SNAKE`, 데이터 속성 → 프로퍼티 `snake_case`. 라벨마다 키 하나를 고유 제약으로.
""")
code('''
KEYS = {"Accident": "case_id", "Industry": "industry_name", "Agent": "agent_name", "RiskFactor": "factor_id"}
schema = schema_from_ontology(onto, KEYS)
mapping_table(schema)
print()
for cypher in schema["constraints"]:
    print(cypher)
print("매핑 안 된 것:", schema["not_mapped"] or "없음")
''')

md("## 전처리 CSV와 맞춰 보기 — 프로퍼티 이름이 CSV 칸 이름과 같은가")
code('''
CSV = {"Accident": "cases.csv", "Industry": "industries.csv", "Agent": "agents.csv", "RiskFactor": "factors.csv"}
FK = {"industry_name", "agent_name", "factor_id"}               # cases.csv에서는 관계로 바뀌는 칸
ok = True
for label, fname in CSV.items():
    with open(OUT / fname, encoding="utf-8-sig") as f:
        cols = next(csv.reader(f))
    props = set(schema["labels"][label]["props"])
    only_csv = [c for c in cols if c not in props and not (c in FK and c != KEYS[label])]
    only_onto = sorted(props - set(cols))
    ok &= not only_csv and not only_onto
    print(f"{'✅' if not only_csv and not only_onto else '⚠️'} {label:<11} {fname:<15} 칸 {cols}"
          + (f" CSV에만: {only_csv}" if only_csv else "") + (f" 설계에만: {only_onto}" if only_onto else ""))
print("모두 일치" if ok else "다른 곳 있음")
''')

md("## 스키마 파일 쓰기 — 적재 노트북(sif_neo4j)이 읽는 것")
code('''
INDEXES = [
    "CREATE INDEX accident_outcome IF NOT EXISTS FOR (n:Accident) ON (n.outcome_est)",    # CQ1·4·5
    "CREATE INDEX accident_fall IF NOT EXISTS FOR (n:Accident) ON (n.is_fall_est)",       # CQ4
]
Path("sif_schema.cypher").write_text(
    "// SIF 스키마 v2 — sif_ontology.ttl에서 schema_from_ontology로 만든 것 (역량 질문 5개 기준)\\n"
    + ";\\n".join(schema["constraints"] + INDEXES) + ";\\n", encoding="utf-8")
spec = {"labels": {lb: {"key": v["key"], "props": sorted(v["props"]), "ko": v["ko"]} for lb, v in schema["labels"].items()},
        "rels": schema["rels"], "csv": CSV}
Path("sif_schema.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"제약 {len(schema['constraints'])} · 인덱스 {len(INDEXES)} · 라벨 {len(spec['labels'])} · 관계 {len(spec['rels'])}")
print(Path("sif_schema.cypher").read_text(encoding="utf-8"))
''')

md("""
## CQ가 데이터로 답이 나오는지 — CSV로 먼저 세어 보기 (Neo4j 적재 전 확인)

Neo4j 결과와 맞춰 볼 기준값입니다.
""")
code('''
factors = pd.read_csv(OUT / "factors.csv", encoding="utf-8-sig").set_index("factor_id")
agents = cases.dropna(subset=["agent_name"])
fatal = cases["outcome_est"] == "사망"
named = ~cases["factor_id"].map(factors["is_other"])                    # '기타 분류' 위험요인 제외

c1 = cases[(cases["industry_name"] == "제조업") & fatal & named]["factor_id"].value_counts().head(3)
print("CQ1", [(k, factors.loc[k, "core_est"][:25], n) for k, n in c1.items()])
print("CQ2", agents["agent_name"].value_counts().head(3).to_dict(), f"(분류 불가 {cases['agent_name'].isna().sum()}건 제외)")
c3 = cases[named].groupby("factor_id")["industry_name"].nunique().sort_values(ascending=False)
print("CQ3", f"2개 이상 업종에 걸친 위험요인 {int((c3 >= 2).sum())}개 / 가장 많이:", [(k, n) for k, n in c3.head(3).items()])
falls = cases[cases["is_fall_est"] & cases["height_m_est"].notna()]
strict = falls[falls["outcome_est"] == "부상"].nlargest(1, "height_m_est").iloc[0]
loose = falls[falls["outcome_est"] != "사망"].nlargest(1, "height_m_est").iloc[0]
print("CQ4", f"엄격(부상) {strict.height_m_est}m {strict.case_id} · 느슨(사망 언급 없음) {loose.height_m_est}m {loose.case_id}")
mfg = cases["industry_name"] == "제조업"
r_m, r_o = 100 * fatal[mfg].mean(), 100 * fatal[~mfg].mean()
print("CQ5", f"제조업 {r_m:.1f}% · 비제조업 {r_o:.1f}% · 차이 {r_o - r_m:.1f}%p")
known = cases["outcome_est"] != "불명"
k_m, k_o = 100 * fatal[mfg & known].mean(), 100 * fatal[~mfg & known].mean()
print("CQ5-b", f"결과 불명 제외: 제조업 {k_m:.1f}% · 비제조업 {k_o:.1f}% · 차이 {k_o - k_m:.1f}%p")
print("      결과 불명 247건 중 제조업", int((~known & mfg).sum()), "건")
''')

md("## CQ를 Cypher로 — 적재 뒤 그대로 돌릴 질의 (08·09 문법) → `sif_cq.cypher`")
code('''
CQ_CYPHER = {
"CQ1 제조업에서 가장 자주 사망으로 이어진 위험 요인은? ('기타 분류' 제외, 상위 3)": """
MATCH (:Industry {industry_name:'제조업'})<-[:IN_INDUSTRY]-(a:Accident {outcome_est:'사망'})-[:HAS_RISK]->(f:RiskFactor {is_other:false})
RETURN f.factor_id AS id, f.core_est AS risk, count(a) AS deaths
ORDER BY deaths DESC, id LIMIT 3""",
"CQ2 사고의 원인이 되는 물체(기인물 유형) 상위 3개는? ('분류 불가'는 노드가 없어 자동 제외)": """
MATCH (g:Agent)<-[:INVOLVES]-(a:Accident)
RETURN g.agent_name AS agent, count(a) AS cases
ORDER BY cases DESC, agent LIMIT 3""",
"CQ3 같은 위험요인이 여러 업종(대분류)에 걸쳐 나타나는 것은? (2개 업종 이상, 상위 10)": """
MATCH (f:RiskFactor {is_other:false})<-[:HAS_RISK]-(a:Accident)-[:IN_INDUSTRY]->(i:Industry)
WITH f, count(DISTINCT i) AS industries, collect(DISTINCT i.industry_name) AS names, count(a) AS cases
WHERE industries >= 2
RETURN f.factor_id AS id, f.core_est AS risk, industries, cases, names
ORDER BY industries DESC, cases DESC LIMIT 10""",
"CQ3-b 2개 이상 업종에 걸친 위험요인은 모두 몇 개인가?": """
MATCH (f:RiskFactor {is_other:false})<-[:HAS_RISK]-(:Accident)-[:IN_INDUSTRY]->(i:Industry)
WITH f, count(DISTINCT i) AS industries
RETURN count(CASE WHEN industries >= 2 THEN 1 END) AS multi_industry, count(f) AS all_named_factors""",
"CQ4 사망으로 이어지지 않은 추락 사고 중 가장 높은 곳은 몇 m? — 엄격: 결과가 '부상'으로 적힌 것만": """
MATCH (a:Accident {is_fall_est:true, outcome_est:'부상'}) WHERE a.height_m_est IS NOT NULL
RETURN a.case_id AS case_id, a.height_m_est AS height_m, a.height_rule AS rule, a.overview AS overview
ORDER BY height_m DESC LIMIT 3""",
"CQ4-b 같은 질문 — 느슨: '사망' 언급이 없는 것 전부(결과 불명 포함)": """
MATCH (a:Accident {is_fall_est:true}) WHERE a.outcome_est <> '사망' AND a.height_m_est IS NOT NULL
RETURN a.case_id AS case_id, a.outcome_est AS outcome, a.height_m_est AS height_m, a.overview AS overview
ORDER BY height_m DESC LIMIT 3""",
"CQ5 제조업과 비제조업 사고의 사망률은 각각 몇 %이고 차이는 몇 %p인가?": """
MATCH (a:Accident)-[:IN_INDUSTRY]->(i:Industry)
WITH i.is_manufacturing AS mfg, a.outcome_est = '사망' AS fatal
WITH count(CASE WHEN mfg THEN 1 END) AS mfg_n, count(CASE WHEN mfg AND fatal THEN 1 END) AS mfg_deaths,
     count(CASE WHEN NOT mfg THEN 1 END) AS non_n, count(CASE WHEN NOT mfg AND fatal THEN 1 END) AS non_deaths
RETURN mfg_deaths, mfg_n, round(100.0 * mfg_deaths / mfg_n, 1) AS mfg_rate,
       non_deaths, non_n, round(100.0 * non_deaths / non_n, 1) AS non_rate,
       round(100.0 * non_deaths / non_n - 100.0 * mfg_deaths / mfg_n, 1) AS gap_pp""",
"CQ5-b 같은 질문 — 결과 '불명'(사망·부상 둘 다 안 적힘)을 빼고 세면?": """
MATCH (a:Accident)-[:IN_INDUSTRY]->(i:Industry) WHERE a.outcome_est <> '불명'
WITH i.is_manufacturing AS mfg, a.outcome_est = '사망' AS fatal
WITH count(CASE WHEN mfg THEN 1 END) AS mfg_n, count(CASE WHEN mfg AND fatal THEN 1 END) AS mfg_deaths,
     count(CASE WHEN NOT mfg THEN 1 END) AS non_n, count(CASE WHEN NOT mfg AND fatal THEN 1 END) AS non_deaths
RETURN mfg_deaths, mfg_n, round(100.0 * mfg_deaths / mfg_n, 1) AS mfg_rate,
       non_deaths, non_n, round(100.0 * non_deaths / non_n, 1) AS non_rate,
       round(100.0 * non_deaths / non_n - 100.0 * mfg_deaths / mfg_n, 1) AS gap_pp""",
}
# 라벨·관계 이름이 스키마에 있는지 대조
labels, rels = set(schema["labels"]), {r["type"] for r in schema["rels"]}
import re
for title, q in CQ_CYPHER.items():
    used_l = set(re.findall(r"\\(\\w*:(\\w+)", q))
    used_r = set(re.findall(r"\\[\\w*:(\\w+)", q))
    bad = (used_l - labels) | (used_r - rels)
    print(f"{'✅' if not bad else '❌'} {title.split()[0]:<6} 라벨 {sorted(used_l)} 관계 {sorted(used_r)}" + (f" 없음: {bad}" if bad else ""))
Path("sif_cq.cypher").write_text("\\n\\n".join(f"// {t}{q};" for t, q in CQ_CYPHER.items()) + "\\n", encoding="utf-8")
print("sif_cq.cypher 작성")
''')

nb = nbf.v4.new_notebook()
nb.cells = cells
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
nbf.write(nb, "11_재해온톨로지_스키마설계.ipynb")
print("작성", len(cells))
