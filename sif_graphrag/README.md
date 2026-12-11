# SIF GraphRAG — 수업 12·13·14·15 사전지식을 SIF 그래프에 적용

LangGraph로 가기 전 단계입니다. 수업에서 배운 검색 도구를 공시 그래프 대신 **SIF 그래프**(`sif_neo4j/`에서 적재한 `Accident`·`Industry`·`Agent`·`RiskFactor`)에 옮겼습니다. 함수 이름은 수업 그대로입니다.

| 파일 | 내용 |
|---|---|
| `sif_rag.py` | 도구 전부. `SifGraphRAG` 클래스 + 순수 파이썬 도우미(`fuse` · `to_docs` · `notes` · `rule_classify`) |
| `15_SIF_GraphRAG_사전지식_적용.ipynb` | 수업 노트북과 같은 순서의 따라 하기(실행 결과 없음 — 위에서부터 실행) |
| `build_notebook.py` | 위 노트북을 다시 만든다(셀 고칠 때는 여기서) |
| `smoke_test.py` | LLM·BGE-M3 없이 배관을 점검(진짜 Neo4j 필요) |

## 수업 → SIF 대응

| 수업 | SIF에서 |
|---|---|
| 12 기준 벡터 RAG `retrieve`·`generate` | 사례 개요 임베딩(`_data/sif_emb.npy`, BGE-M3) 위의 numpy 검색. **질문만** 임베딩한다 |
| 12-3 질문 유형 분류 | 카드 10장(`CARDS`), `rule_classify`(낱말 규칙 기준선) + `classify`(LLM, 실패하면 규칙) |
| 12-4 `ROUTES` | local → `hybrid` · multi_hop/aggregate → `text2cypher` · global → `global_search` |
| 13 `find_chunk_ids` → `expand` | chunk_id = **case_id**. 같은 위험요인·기인물로 이어진 이웃 사례 (`'기타 분류'` 제외) |
| 13-3 RRF `fuse` · 13-4 각주 `notes` | 그대로 |
| 14 Text2Cypher | 스키마 + 시스템 메시지의 SIF 약속(`outcome_est`·`is_other`·'분류 불가') + 번역 예문 4개(CQ와 겹치지 않게). `explain_check` · `run_readonly` · 재시도 3번 · `compare`(CQ 5개 정답지) |
| 15 커뮤니티 요약 · map-reduce | **무리 = 업종 대분류 8개**(GDS `community`가 없어서). 재료는 Cypher, 보고서는 LLM, 같은 (무리·질문)은 보관함, `tally`로 숫자 검산 |

## 설계 판단(바꿀 수 있는 것)
- **무리를 업종으로 했다.** 위험요인·기인물 그래프에 Louvain을 돌린 무리가 필요하면 `community_ids`·`community_facts`만 바꾸면 된다.
- **근거가 없으면 LLM을 부르지 않는다.** 집계 질문이 빈 결과일 때 벡터 검색으로 대신 답하면 그럴듯하게 틀린다(수업 Q2).
- **`expand`의 동점은 질문과의 유사도**로 깬다. 위험요인 하나에 사례가 수백 건이라 `case_id` 순으로만 자르면 질문과 무관한 사례가 온다.
- `_est` 값(사망·부상·추락·높이)은 추정이다. 답 프롬프트와 map 프롬프트에 '추정임을 밝히라'고 적었다.

## 점검 결과 (2026-12-11, Neo4j 5.26 Community, APOC 없이)
`smoke_test.py` **47개 항목 통과** — 그래프 적재 수 · 임베딩 행 순서(원본 md5 번호) · 번호표 구름다리 · `expand` · RRF 손 계산 · `EXPLAIN` 반려/통과 · 읽기 전용 쓰기 거부 · 재시도 루프 · 정답 Cypher 5개(F0004 105 · 지게차 190 · F0006 7개 업종 · 7.8m · 20.1%p) · map-reduce와 보관함 · 검산 · 질문 분류 10/10.

**하지 않은 것** — 진짜 LLM(`gpt-6-luna`)과 BGE-M3로는 돌리지 못했다(이 환경에서 키·모델 없음). 그래서 LLM이 쓴 Cypher가 정답지와 얼마나 맞는지(`compare` 결과)는 **아직 모른다**. 노트북은 셀 문법만 검사했고 끝까지 실행하지 않았다. 규칙 분류 10/10은 카드에 맞춰 짠 것이라 새 질문에는 틀릴 수 있다.

## 발견한 것
- `preprocess/out/factors.csv`에서 `'기타 분류'`가 아닌 위험요인 2개(F0104 합선·단락, F0109 잠수작업, 사례 6건)는 『』가 없어 `core_est`가 비어 있다. `sif_cq.cypher`의 CQ 결과 1~3위에는 영향이 없지만, 이름을 `core_est`로만 꺼내면 null이 나온다. 이 모듈은 `coalesce(core_est, text)`로 처리했다.
- LangChain 프롬프트에 Cypher의 `{...}` 맵 표기를 그대로 쓰면 템플릿 변수로 읽힌다(`{{ }}`로 이스케이프). 시스템 메시지에 약속을 적을 때 주의.

## 실행
```bash
python sif_graphrag/smoke_test.py          # Neo4j만 있으면 됨(NEO4J_URI · NEO4J_PASSWORD)
```
노트북은 수업과 같은 `db-neo4j`와 `.env`(`NEO4J_PASSWORD` · `OPENAI_API_KEY`; 비밀번호가 없으면 노트북이 안내하고 멈춘다)로 `sif_graphrag/` 또는 프로젝트 루트에서 연다. LLM 모델은 `SIF_LLM_MODEL`(기본 `gpt-6-luna`)로 바꾼다.
