# sif_raw.json 전처리 v2 — 역량 질문 5개 기준

실행: `python sif_preprocess.py <sif_raw.json> out`  (pandas만 필요). 이전 버전은 `../preprocess_v1/`.

## 역량 질문(CQ)에서 출발
| CQ | 질문 | 필요한 값 |
|---|---|---|
| 1 | 제조업에서 가장 자주 사망으로 이어진 위험 요인은? | 업종 대분류 · 위험요인 · 사망 여부 |
| 2 | 사고의 원인이 되는 물체 상위 3개는? | 기인물(사고 원인 물체) 유형 |
| 3 | 같은 위험요인이 여러 업종에 걸쳐 나타나는 것은? | 위험요인 · 업종 대분류 |
| 4 | 사망으로 이어지지 않은 추락 사고 중 가장 높이서 떨어진 경우는 몇 m? | 사고 결과 · 추락 여부 · 높이 · 개요 원문 |
| 5 | 제조업과 비제조업 사고의 사망률 차이는? | 업종 대분류(제조업 여부) · 사망 여부 |

## v1에서 뺀 것 / 더한 것
| | 항목 | 이유 |
|---|---|---|
| 뺌 | 업종 중·소분류(industries 195줄 → 8줄), broader_key | CQ의 '업종'·'제조업'은 대분류 |
| 뺌 | 기인물 세부 530종(equipment.csv) | CQ2는 유형(괄호 앞) 62종으로 셈 → agents.csv |
| 뺌 | situations · measures · measure_types · case_measures | 작업 상황·대책을 묻는 CQ 없음 |
| 뺌 | year_est · month_est · source_index · equipment_raw · accident_type_est/hit | 어느 CQ에도 안 쓰임 |
| 바꿈 | is_fatal_est(참/거짓) → **outcome_est**(사망/부상/불명) | '사망 언급 없음'과 '부상'을 나눠야 CQ4에 정직하게 답함 |
| 더함 | **is_fall_est**, **height_rule**, industries의 **is_manufacturing** | CQ4·CQ5 |
| 고침 | 높이 규칙: '미터'·'H≒N'도 읽고, 추락 지점을 가리키는 표현을 우선 | v1은 개요의 첫 "N m"을 그대로 씀 |
| 고침 | 사망 낱말에 '익사'·'숨지다' 추가 (1,768 → 1,770) | "떨어져 익사" 같은 사례 |

## 출력 CSV (out/, UTF-8 BOM)
| 파일 | 줄 | 키 | 칸 |
|---|---|---|---|
| cases.csv | 2,144 | case_id (SIF00001~, 원본 순서) | overview, industry_name, agent_name, factor_id, outcome_est, is_fall_est, height_m_est, height_rule |
| industries.csv | 8 | industry_name (대분류) | is_manufacturing |
| agents.csv | 62 | agent_name (orgtNm 괄호 앞) | — |
| factors.csv | 115 | factor_id (F0001~) | text, core_est(『』 안 구절), is_other('기타 분류' 15종) |

## 규칙과 추정 (`_est` 칸)
- outcome_est: '사망·익사·숨지' → 사망 1,770 / '부상·화상·골절·요양…'(신체에 쓰인 '절단' 꼴만) → 부상 127 / 둘 다 없음 → 불명 247 (불명 중 238건이 제조업)
- is_fall_est: '추락', '떨어짐', '(로|에서|아래|굴러|함께|같이) 떨어…' 중 하나, 단 떨어진 물체에 맞은 사고는 제외 → 678건
- height_m_est: 추락 사고에서 규칙 우선순위대로 첫 값 (450건). height_rule에 어느 규칙인지 남김:
  `추락·떨어짐(약 Nm)` > `추락높이 Nm` > `Nm 아래·높이에서` > `높이 Nm` > `H≒N` > `약 Nm` > `Nm`
- 기인물 '분류 불가' 297건은 agent_name을 비움(노드·관계 없음)
- 버린 원본 칸: disasterType(전부 null), cateSeNm·_cateSeCd(전부 같은 값), sifMclsfNm·sifSclsfNm·situation·dcrsCntrplnCn(CQ에 안 쓰임)

## 강의 노트북에서 가져온 패턴
08 셀 44·46 to_rows / 09 셀 41 자릿수 ID / 07 셀 13 노드마다 고유 키 칸 하나
