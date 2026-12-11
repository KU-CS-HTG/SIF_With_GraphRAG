"""강의 노트북 04·05·07의 _check.py 도우미를 이 프로젝트용으로 다시 적은 것.

_check.py 원본은 프로젝트 파일에 없어서, 노트북에서 부르는 이름과 쓰는 법
(read_turtle, infer, short, snake, cq_lint, class_diagram, coverage,
schema_from_ontology, mapping_table)을 그대로 맞춰 새로 구현했습니다.
동작은 노트북 출력과 설명을 보고 맞춘 것이라 원본과 세부가 다를 수 있습니다(추정).
"""
from __future__ import annotations

import re

import owlrl
from rdflib import OWL, RDF, RDFS, BNode, Graph, Namespace, URIRef

KG = Namespace("https://example.org/kg/")

PREFIX_BLOCK = """
@prefix kg:   <https://example.org/kg/> .
@prefix rdf:  <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix owl:  <http://www.w3.org/2002/07/owl#> .
@prefix xsd:  <http://www.w3.org/2001/XMLSchema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix dct:  <http://purl.org/dc/terms/> .
"""


def short(term) -> str:
    """IRI를 kg:Accident 같은 짧은 이름으로 (04 show()와 같은 모양)."""
    s = str(term)
    for pfx, ns in (("kg:", str(KG)), ("rdfs:", str(RDFS)), ("owl:", str(OWL)), ("rdf:", str(RDF)),
                    ("skos:", "http://www.w3.org/2004/02/skos/core#"),
                    ("prov:", "http://www.w3.org/ns/prov#"),
                    ("xsd:", "http://www.w3.org/2001/XMLSchema#")):
        if s.startswith(ns):
            return pfx + s[len(ns):]
    return s


def local(term) -> str:
    return re.split(r"[/#]", str(term))[-1]


def snake(name: str) -> str:
    """accId → acc_id, RiskFactor → risk_factor (07 셀 29의 snake와 같은 쓰임)."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def upper_snake(name: str) -> str:
    """inIndustry → IN_INDUSTRY (객체 속성 → 관계 타입)."""
    return snake(name).upper()


def read_turtle(text: str) -> Graph:
    g = Graph()
    g.parse(data=text, format="turtle")
    print(f"트리플 {len(g)}개를 읽었습니다")
    return g


def load_ontology(path: str) -> tuple[Graph, str]:
    text = open(path, encoding="utf-8").read()
    g = Graph()
    g.parse(data=text, format="turtle")
    return g, text


def infer(g: Graph, quiet: bool = False) -> set:
    """owlrl 추론 후, 새로 생긴 kg: 트리플만 돌려준다 (04 new_facts와 같은 생각)."""
    before = set(g)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    new = {(s, p, o) for (s, p, o) in set(g) - before
           if str(s).startswith(str(KG)) and str(p).startswith((str(KG), str(RDF.type)))
           and (p != RDF.type or str(o).startswith(str(KG)))}
    if not quiet:
        for s, p, o in sorted(new, key=lambda t: tuple(map(short, t)))[:40]:
            print("  +", short(s), short(p), short(o))
        print(f"— 새 사실 {len(new)}개")
    return new


VAGUE = ("알려 줘", "알려줘", "대해", "어때", "는?", "은?")
ANSWER_SHAPE = ("몇", "무엇", "어느", "어떤", "누구", "가장", "상위", "목록", "은?", "는?", "인가", "가?")


def cq_lint(cqs: list[tuple[str, str]]) -> list[str]:
    """역량 질문 점검: 답이 이름·숫자로 나오는가, 구체적 대상이 있는가 (05 셀 6의 cq_lint 흉내)."""
    problems = []
    for cid, q in cqs:
        body = q.strip()
        if len(body) < 15:
            problems.append(f"{cid}: 너무 짧다 — 대상·조건을 더 적는다")
        if any(body.endswith(v) for v in ("알려 줘", "알려줘")):
            problems.append(f"{cid}: '알려 줘'는 답의 모양이 없다")
        if not any(k in body for k in ("몇", "가장", "상위", "어느", "어떤", "무엇", "누구", "목록", "몇 건", "몇 곳")):
            problems.append(f"{cid}: 답이 이름·숫자로 나오는 말(몇/가장/어느/어떤…)이 없다")
    for p in problems:
        print("⚠️", p)
    if not problems:
        print(f"✅ {len(cqs)}개 모두 통과")
    return problems


def class_diagram(g: Graph) -> list[str]:
    """클래스 계층을 글로 그린다."""
    classes = {c for c in g.subjects(RDF.type, OWL.Class) if not isinstance(c, BNode)}
    lines = []
    for c in sorted(classes, key=short):
        label = g.value(c, RDFS.label)
        parents = [short(p) for p in g.objects(c, RDFS.subClassOf)]
        lines.append(f"{short(c):<18} {label or '':<10}" + (f" ⊂ {', '.join(parents)}" if parents else ""))
    print("\n".join(lines))
    return lines


def coverage(design: Graph, needs: dict[str, list[str]]) -> tuple[dict, set]:
    """CQ마다 필요한 이름이 설계에 있는지 (05 셀 22의 coverage)."""
    defined = {short(s) for s in design.subjects(RDF.type, None)
               if (s, RDF.type, OWL.Class) in design or (s, RDF.type, OWL.ObjectProperty) in design
               or (s, RDF.type, OWL.DatatypeProperty) in design}
    missing = {}
    used = set()
    for cid, names in needs.items():
        miss = [n for n in names if n not in defined]
        used.update(names)
        print(f"{'✅' if not miss else '❌'} {cid}: " + ("모두 있음" if not miss else "없음 → " + ", ".join(miss)))
        if miss:
            missing[cid] = miss
    unused = {n for n in defined if n.startswith("kg:")} - used
    print(f"어느 CQ에도 안 쓰인 이름 {len(unused)}개: {', '.join(sorted(unused))}")
    return missing, unused


def _classes(g: Graph, node) -> list[str]:
    """domain/range가 owl:unionOf 묶음이면 풀어서 클래스 이름 목록으로."""
    from rdflib.collection import Collection
    u = g.value(node, OWL.unionOf)
    if u is not None:
        return [local(x) for x in Collection(g, u)]
    return [local(node)]


def schema_from_ontology(g: Graph, keys: dict[str, str | None],
                         pairs: dict[str, list[tuple[str, str]]] | None = None,
                         rel_props: dict[str, list[str]] | None = None) -> dict:
    """온톨로지(설계도) → Neo4j 스키마(시공 도면). 07 📦 7-2의 매핑 규칙:
    - owl:Class            → 노드 라벨 (로컬 이름 그대로)
    - rdfs:subClassOf       → 상위 라벨을 함께 붙임 (키가 None이면 제약 없음)
    - owl:ObjectProperty    → 관계 타입 UPPER_SNAKE, 방향은 domain → range
    - owl:DatatypeProperty  → 노드 프로퍼티 snake_case
    - keys[라벨]            → 고유 제약 CREATE CONSTRAINT … IS UNIQUE
    이 프로젝트에서 더한 것: domain/range의 owl:unionOf 풀기, pairs로 관계 앞뒤 직접 지정
    (BROADER처럼 라벨 쌍이 정해진 것), rel_props로 관계 프로퍼티(RDF로는 못 적는 '끈의 메모').
    """
    pairs = pairs or {}
    rel_props = rel_props or {}
    labels, rels, rows, not_mapped = {}, [], [], []
    for c in sorted((c for c in g.subjects(RDF.type, OWL.Class) if not isinstance(c, BNode)), key=short):
        name = local(c)
        parents = [local(p) for p in g.objects(c, RDFS.subClassOf) if (p, RDF.type, OWL.Class) in g]
        labels[name] = {"label": ":".join([name] + parents), "key": keys.get(name), "props": [],
                        "ko": str(g.value(c, RDFS.label) or "")}
        rows.append(("클래스", short(c), labels[name]["ko"], "라벨 :" + labels[name]["label"]))
        if name not in keys:
            not_mapped.append((short(c), "클래스", "키 딕셔너리에 없음"))
    for p in sorted(g.subjects(RDF.type, OWL.DatatypeProperty), key=short):
        doms = [c for d in g.objects(p, RDFS.domain) for c in _classes(g, d)]
        rng = [short(r) for r in g.objects(p, RDFS.range)]
        for d in doms:
            if d in labels:
                labels[d]["props"].append(snake(local(p)))
        rows.append(("데이터 속성", short(p), str(g.value(p, RDFS.label) or ""),
                     f"{'/'.join(doms)}.{snake(local(p))} : {'/'.join(rng)}"))
        if not doms:
            not_mapped.append((short(p), "데이터 속성", "domain 없음"))
    for p in sorted(g.subjects(RDF.type, OWL.ObjectProperty), key=short):
        doms = [c for d in g.objects(p, RDFS.domain) for c in _classes(g, d)]
        rngs = [c for r in g.objects(p, RDFS.range) for c in _classes(g, r)]
        if (p, RDF.type, OWL.TransitiveProperty) in g and str(p).endswith("Transitive"):
            not_mapped.append((short(p), "추이적 속성", "Neo4j에서는 가변 길이 경로 [:BROADER*]로 대신"))
            continue
        t = upper_snake(local(p))
        ps = pairs.get(local(p)) or [(d, r) for d in doms or ["?"] for r in rngs or ["?"]]
        if ("?", "?") in ps or any("?" in x for x in ps):
            not_mapped.append((short(p), "객체 속성", "domain/range 없음 — pairs로 정해 주어야 함"))
            continue
        for d, r in ps:
            rels.append({"type": t, "from": d, "to": r, "props": rel_props.get(t, [])})
            extra = f" {{{', '.join(rel_props[t])}}}" if rel_props.get(t) else ""
            rows.append(("객체 속성", short(p), str(g.value(p, RDFS.label) or ""),
                         f"(:{d})-[:{t}{extra}]->(:{r})"))
    constraints = [f"CREATE CONSTRAINT {snake(lb)}_key IF NOT EXISTS FOR (n:{lb}) REQUIRE n.{k} IS UNIQUE"
                   for lb, k in keys.items() if k]
    return {"labels": labels, "rels": rels, "rows": rows, "constraints": constraints, "not_mapped": not_mapped}


def mapping_table(schema: dict, kinds: tuple[str, ...] = ("클래스", "데이터 속성", "객체 속성")) -> None:
    for kind, onto, ko, neo in schema["rows"]:
        if kind in kinds:
            print(f"{kind:<6} {onto:<24} {ko:<14} → {neo}")
