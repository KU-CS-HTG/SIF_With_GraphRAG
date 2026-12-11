# SIF 위험성평가 GraphRAG 예시

`sif_raw.json`(산업재해 사례 2,144건) → 역량 질문(CQ) 5개 → 전처리 → 온톨로지·스키마 → Neo4j 적재.

| 순서 | 폴더 | 내용 |
|---|---|---|
| 1 | `preprocess/` | `sif_preprocess.py`: JSON → CSV 4개(`out/`) |
| 2 | `sif_design/` | CQ 5개 → 온톨로지(`.ttl`) · 스키마(`.cypher`, `.json`) · CQ 질의(`sif_cq.cypher`) |
| 3 | `sif_neo4j/` | CSV를 Neo4j에 적재하고 CQ 실행, CSV 값과 대조 |
| 4 | `sif_graphrag/` | 수업 12~15(RAG→GraphRAG · 벡터+그래프 · Text2Cypher · 전역 검색) 도구를 SIF에 적용 — LangGraph 전 단계 |
| — | `_data/` | 원본 예시 노트북과 BGE-M3 임베딩 (이 흐름과는 별개) |

각 폴더의 README에 상세 설명이 있습니다. 실행 순서는 `preprocess` → `sif_design` → `sif_neo4j`입니다.

```bash
python preprocess/sif_preprocess.py sif_raw.json preprocess/out
```

## 재현성 점검 (2026-12-11)
- 전처리를 다시 돌린 결과가 `preprocess/out/*.csv` 4개와 바이트 단위로 같습니다.
- CSV만으로 pandas에서 CQ 5개를 다시 세어 README의 답과 일치함을 확인했습니다. Neo4j 실행은 이 환경에 DB가 없어 하지 않았고, 노트북에 저장된 실행 결과를 기준으로 봤습니다.
- `sif_raw.json`과 `_data/sif_raw.json`은 같은 파일입니다.

## 주의할 점
- `_est` 칸(사망·부상·추락·높이)은 개요 문장에서 규칙으로 뽑은 추정값입니다.
- CQ4 엄격 답(7.8m)은 '부상'이라는 낱말이 문장에 있으면 부상으로 판정합니다. 추락한 사람이 아닌 다른 사람의 부상일 수도 있습니다(예: SIF00573).
- CQ5의 사망률 차이는 사례집에 실린 사례 기준이며, 비제조업은 사망 사례 위주로 수록돼 있습니다.
