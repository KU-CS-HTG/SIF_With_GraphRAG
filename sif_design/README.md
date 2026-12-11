# 산업재해(SIF) 온톨로지 · Neo4j 스키마 v2 — 역량 질문 5개 기준

`11_재해온톨로지_스키마설계.ipynb` 한 개에서 모든 파일이 다시 만들어집니다(실행 결과가 셀에 남아 있음, Neo4j 없이 돎, `rdflib`·`owlrl`·`pandas`). 노트북 셀은 `build_notebook.py`로 다시 만들 수 있습니다. 이전 버전은 `../sif_design_v1/`.

## 설계 순서 (강의 05 → 04 → 07)
1. **📦5-1 역량 질문** — 받은 5개를 `cq_lint`에 넣으면 CQ3·CQ5가 '답의 모양이 없다'로 걸림 → 뜻은 그대로, 답이 이름·숫자로 나오게 다듬음
2. **📦5-2 포스트잇** — 질문에 나온 말만: 클래스 4(재해 사례·업종·기인물·위험 요인), 관계 3, 값 4
3. **📦5-5 coverage로 v1에 대 보기** — ❌ = 더할 것 6개(outcomeEst·isFallEst·heightRule·isManufacturing·agentName·industryName), 안 쓰인 이름 = 뺄 것 36개(클래스 7개 포함)
4. **📦5-4 클래스냐 값이냐** — 사망/추락/제조업은 서랍(클래스)이 아니라 이름표(값). 사망 여부는 참/거짓 대신 사망/부상/불명
5. **📦5-3·5-5 v2 설계도** — 납작한 네 상자, coverage 모두 ✅ · 안 쓰인 이름 0개
6. **📦4-6 SPARQL** — CSV 전체를 RDF로 올려 CQ5를 설계 이름만으로 답함(Neo4j 결과와 같음)
7. **📦7-2 매핑** — 라벨 4 · 관계 3 · 고유 제약 4 · 인덱스 2, 프로퍼티 이름 = CSV 칸 이름(✅)
8. CSV로 CQ 답 미리 세기 → `sif_cq.cypher` 작성

## v1에서 빼고 더한 것
| v1 | v2 | 이유 |
|---|---|---|
| 업종 대·중·소 + BROADER | 대분류 8개만 | CQ의 업종은 대분류 |
| Agent(세부 530) + AgentType(62) | Agent = 유형 62 | CQ2 '물체 상위 3개'는 유형 수준 |
| Situation, Measure, MeasureType | 뺌 | 묻는 CQ 없음 |
| AccidentType 12 + OF_TYPE | 값 is_fall_est | CQ4는 추락 하나만 물음 |
| Document·Chunk 근거 층 | 뺌, 원문은 overview 값 | 출처 질문 없음. CQ4 확인용 원문만 |
| is_fatal_est 참/거짓 | outcome_est 사망/부상/불명 | CQ4 '사망으로 이어지지 않은' |
| — | is_manufacturing, height_rule | CQ5, CQ4 근거 |

## 파일
| 파일 | 내용 |
|---|---|
| `sif_ontology.ttl` | 온톨로지 v2 (클래스 4, 객체 속성 3, 데이터 속성 13) |
| `sif_schema.cypher` | 고유 제약 4 + 인덱스 2 — 적재 전에 그대로 실행 |
| `sif_schema.json` | 라벨·키·프로퍼티·관계와 원천 CSV |
| `sif_cq.cypher` | CQ 5개(+ CQ3-b·CQ4-b·CQ5-b 보조 질의) |
| `kg_helpers.py` | 강의 `_check.py` 도우미를 같은 이름으로 다시 적은 것(v1과 같음) **[추정: 원본이 없어 출력 보고 맞춤]** |

## 그래프 모양
```
(:Accident {case_id, overview, outcome_est, is_fall_est, height_m_est, height_rule})
   -[:IN_INDUSTRY]->(:Industry {industry_name, is_manufacturing})
   -[:INVOLVES]->(:Agent {agent_name})                 '분류 불가' 297건은 선 없음
   -[:HAS_RISK]->(:RiskFactor {factor_id, text, core_est, is_other})
```

## CSV로 미리 센 답 (Neo4j 결과와 같음)
- CQ1: F0004 '설비를 정지시키지 않거나 전원을 차단하지 않은 상태에서 정비·보수·청소…' 105건 (제조업 사망 1,005건 중)
- CQ2: 지게차 190 · 생산설비 132 · 사다리 131
- CQ3: 2개 이상 업종에 걸친 위험요인 80개(기타 제외 100개 중), 최다 F0006 '운행경로 상의 지형…' 7개 업종
- CQ4: 부상이 적힌 추락 중 최고 7.8m(SIF00194) · '사망' 언급 없는 것 전부로 넓히면 20m(SIF00277, 결과 불명)
- CQ5: 제조업 75.0% · 비제조업 95.1% → 20.1%p (결과 불명 제외 시 91.2% · 96.2% → 5.0%p)

## 추정·주의
- `_est` 칸은 모두 개요 문장에서 규칙으로 뽑은 값. 원본에 결과·사고 유형 칸이 없음.
- 사망률은 중대재해 사례집에 실린 사례 기준(비제조업은 거의 사망 사례만 실림).
