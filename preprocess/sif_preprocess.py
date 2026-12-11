"""sif_raw.json(산업재해 사례) → 지식그래프 적재용 CSV 전처리 — v2 (역량 질문 5개 기준)

v2는 강의 05 방식대로 역량 질문(CQ)에서 출발해, CQ에 필요한 값만 뽑는다.
  CQ1 제조업에서 가장 자주 사망으로 이어진 위험 요인은?           → 업종 대분류 · 위험요인 · 사망 여부
  CQ2 사고의 원인이 되는 물체(기인물) 상위 3개는?                 → 기인물 유형(괄호 앞)
  CQ3 같은 위험요인이 여러 업종에 걸쳐 나타나는 것은?             → 위험요인 · 업종 대분류
  CQ4 사망으로 이어지지 않은 추락 사고 중 가장 높은 곳은 몇 m?   → 결과(사망/부상/불명) · 추락 여부 · 추락 높이 · 개요 원문(근거 확인)
  CQ5 제조업과 비제조업 사고의 사망률 차이는?                     → 업종 대분류 · 사망 여부

v1(preprocess_v1/)에서 뺀 것: 업종 중·소분류, 기인물 세부(530종), 작업 상황, 대책·대책 유형·사례-대책,
  발생 연·월, 원본 순번, 사고 유형 12종 — 어느 CQ에도 쓰이지 않는다.
v2에서 더한 것: outcome_est(사망/부상/불명 3값), is_fall_est(추락 여부), 높이 규칙 개선(미터·우선순위),
  사망 낱말 확대(익사·숨지다).

강의 노트북에서 가져온 패턴
- 08 셀 44·46 : pandas DataFrame으로 표를 만들고 to_rows()로 NaN→None 사전 리스트로 바꾼다
- 09 셀 41    : 번호를 자릿수 채워 ID로 만든다(f"D{i:05d}")
- 07 셀 13·08 : 노드마다 고유 키 칸 하나 → Neo4j 고유 제약 + MERGE 대상

실행:  python sif_preprocess.py <sif_raw.json> [출력폴더]
'추정'이 붙은 칸(_est)은 규칙으로 뽑은 값이라 틀릴 수 있다.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd


# ── 공통 도우미 ─────────────────────────────────────────────
def clean(s) -> str | None:
    """NFKC 정규화 + 공백 하나로 접기. 빈 값은 None."""
    if s is None:
        return None
    s = unicodedata.normalize("NFKC", str(s))
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def to_rows(df: pd.DataFrame) -> list[dict]:            # 08 셀 46 그대로
    clean_df = df.astype(object).where(df.notna(), None)
    return clean_df.to_dict("records")


# ── CQ1·CQ4·CQ5 — 사고 결과 ─────────────────────────────────
# 원본에 결과 칸이 없어 개요 문장으로 판정한다(추정).
# v1은 '사망' 한 낱말로 참/거짓만 냈지만, 사망 언급이 없는 사례 중 상당수는 결과를 아예 적지 않았다
# (예: "…떨어짐(약 20m)"). CQ4의 '사망으로 이어지지 않은'을 정직하게 답하려면 '부상'과 '불명'을 나눠야 한다.
FATAL_WORDS = ["사망", "익사", "숨지", "숨져", "숨진", "숨졌"]
INJURY_WORDS = ["부상", "화상", "골절", "이 절단", "가 절단", "절단됨", "절단되", "요양", "상해", "다침", "다쳐", "두부 손상",
                "을 입음", "를 입음", "을 입었", "를 입었", "을 당함", "를 당함", "치료"]


# '절단'·'손상'은 "대차를 절단하던 중", "톤백의 손상부위"처럼 작업·물건에도 나와 신체에 쓰인 꼴만 센다.


def outcome(text: str) -> str:
    if any(w in text for w in FATAL_WORDS):
        return "사망"
    if any(w in text for w in INJURY_WORDS):
        return "부상"
    return "불명"


# ── CQ4 — 추락 여부와 높이 ──────────────────────────────────
FALL = re.compile(r"추락|떨어짐|(?:로|에서|아래|굴러|함께|같이)\s*떨어")   # "운반구가 떨어지면서 끼임"처럼 물체가 떨어진 것은 빼려고 앞말을 본다
OBJECT_FALL = re.compile(r"(낙하|떨어(진|지는|지면서|져))[^,.]{0,20}(에 맞|에 부딪|에 깔|이 맞|가 맞|맞아|맞고|맞음)")
NUM = r"(\d+(?:\.\d+)?)\s*(?:~\s*\d+(?:\.\d+)?\s*)?"   # '3~7m'는 앞 숫자
UNIT = r"(?:m|M|미터)(?![a-zA-Z0-9²³])"
HEIGHT_RULES = [                                       # 위에서부터 처음 맞는 규칙 하나 — 추락 지점을 직접 가리키는 표현 순
    ("추락·떨어짐(약 Nm)", re.compile(r"(?:추락|떨어짐|떨어져|떨어졌)\s*\(\s*(?:약|≒|높이)?\s*" + NUM + UNIT)),
    ("추락높이 Nm", re.compile(r"(?:추락|떨어진)\s*높이\s*(?:약|≒|:)?\s*" + NUM + UNIT)),
    ("Nm 아래·높이에서", re.compile(NUM + UNIT + r"\s*(?:정도\s*)?(?:아래|하부|밑|높이에서|높이의|지점에서|높이 에서)")),
    ("높이 Nm", re.compile(r"높이\s*(?:약|≒|:)?\s*" + NUM + UNIT)),
    ("H≒N", re.compile(r"[Hh]\s*[≒=:]\s*" + NUM)),
    ("약 Nm", re.compile(r"(?:약|≒)\s*" + NUM + UNIT)),
    ("Nm", re.compile(NUM + UNIT)),
]


def fall_and_height(text: str) -> tuple[bool, float | None, str | None]:
    """(추락 여부, 높이 m, 근거 규칙). 떨어진 물체에 맞은 사고는 추락이 아니다('추락'이 따로 나오면 추락)."""
    is_fall = bool(FALL.search(text)) and ("추락" in text or not OBJECT_FALL.search(text))
    if not is_fall:
        return False, None, None
    for name, rx in HEIGHT_RULES:
        m = rx.search(text)
        if m:
            h = float(m.group(1))
            if 0 < h <= 100:                           # 100m 넘는 값은 거리·길이로 본다
                return True, h, name
    return True, None, None


# ── CQ2 — 기인물 유형 ─────────────────────────────────────
NO_AGENT = "분류 불가"


def agent_type(name: str) -> str:
    """'크레인(천장주행크레인)' → '크레인', '기타 차량[리치…]' → '기타 차량' (v1 split_equipment의 앞부분)"""
    m = re.match(r"^([^(\[]+?)\s*[(\[](.*)[)\]]$", name)
    return m.group(1).strip() if m else name


# ── CQ1·CQ3 — 위험요인 ────────────────────────────────────
def factor_core(text: str) -> tuple[str | None, bool]:
    """『…』 안의 핵심 구절과 '기타 분류' 여부(기타는 사례마다 내용이 달라 '같은 위험요인'으로 세지 않는다)."""
    m = re.search(r"『(.+?)』", text)
    return (m.group(1).strip() if m else None), text.startswith("기타 분류")


# ── 실행 ─────────────────────────────────────────────────
def main(src: str, out_dir: str) -> None:
    raw = json.loads(Path(src).read_text(encoding="utf-8"))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    cases = []
    industries: dict[str, dict] = {}
    agents: dict[str, dict] = {}
    factors: dict[str, dict] = {}

    for i, rec in enumerate(raw, start=1):
        case_id = f"SIF{i:05d}"                          # 09 셀 41 방식 — 원본 순서 기준(원본에 ID 없음)
        text = clean(rec["disasterOverview"])

        ind = re.sub(r"\s", "", clean(rec["sifLclsfNm"]))       # 대분류만 — '농  업'→'농업'
        industries.setdefault(ind, {"industry_name": ind, "is_manufacturing": ind == "제조업"})

        raw_agent = clean(rec["orgtNm"])
        ag = None if raw_agent == NO_AGENT else agent_type(raw_agent)   # '분류 불가'는 노드를 만들지 않는다
        if ag:
            agents.setdefault(ag, {"agent_name": ag})

        fac = clean(rec["disasterFactor"])
        if fac not in factors:
            core, other = factor_core(fac)
            factors[fac] = {"factor_id": f"F{len(factors) + 1:04d}", "text": fac,
                            "core_est": core, "is_other": other}

        is_fall, height, rule = fall_and_height(text)
        cases.append({"case_id": case_id, "overview": text,
                      "industry_name": ind, "agent_name": ag, "factor_id": factors[fac]["factor_id"],
                      "outcome_est": outcome(text), "is_fall_est": is_fall,
                      "height_m_est": height, "height_rule": rule})

    tables = {
        "cases": pd.DataFrame(cases),
        "industries": pd.DataFrame(industries.values()),
        "agents": pd.DataFrame(agents.values()),
        "factors": pd.DataFrame(factors.values()),
    }
    for name, df in tables.items():
        df.to_csv(out / f"{name}.csv", index=False, encoding="utf-8-sig")   # 엑셀에서도 한글이 깨지지 않게
        print(f"{name:<12} {len(df):>6}줄  칸 {list(df.columns)}")

    c = tables["cases"]
    print(f"\n사례 {len(c)} · 결과(추정) {c['outcome_est'].value_counts().to_dict()}"
          f" · 기인물 분류 불가 {c['agent_name'].isna().sum()}")
    print(f"추락(추정) {int(c['is_fall_est'].sum())} · 높이 뽑음 {c['height_m_est'].notna().sum()}"
          f" · 높이 규칙 {c['height_rule'].value_counts().to_dict()}")


if __name__ == "__main__":
    here = Path(__file__).parent
    main(sys.argv[1] if len(sys.argv) > 1 else str(here / "sif_raw.json"),
         sys.argv[2] if len(sys.argv) > 2 else str(here / "out"))
