// CQ1 제조업에서 가장 자주 사망으로 이어진 위험 요인은? ('기타 분류' 제외, 상위 3)
MATCH (:Industry {industry_name:'제조업'})<-[:IN_INDUSTRY]-(a:Accident {outcome_est:'사망'})-[:HAS_RISK]->(f:RiskFactor {is_other:false})
RETURN f.factor_id AS id, f.core_est AS risk, count(a) AS deaths
ORDER BY deaths DESC, id LIMIT 3;

// CQ2 사고의 원인이 되는 물체(기인물 유형) 상위 3개는? ('분류 불가'는 노드가 없어 자동 제외)
MATCH (g:Agent)<-[:INVOLVES]-(a:Accident)
RETURN g.agent_name AS agent, count(a) AS cases
ORDER BY cases DESC, agent LIMIT 3;

// CQ3 같은 위험요인이 여러 업종(대분류)에 걸쳐 나타나는 것은? (2개 업종 이상, 상위 10)
MATCH (f:RiskFactor {is_other:false})<-[:HAS_RISK]-(a:Accident)-[:IN_INDUSTRY]->(i:Industry)
WITH f, count(DISTINCT i) AS industries, collect(DISTINCT i.industry_name) AS names, count(a) AS cases
WHERE industries >= 2
RETURN f.factor_id AS id, f.core_est AS risk, industries, cases, names
ORDER BY industries DESC, cases DESC LIMIT 10;

// CQ3-b 2개 이상 업종에 걸친 위험요인은 모두 몇 개인가?
MATCH (f:RiskFactor {is_other:false})<-[:HAS_RISK]-(:Accident)-[:IN_INDUSTRY]->(i:Industry)
WITH f, count(DISTINCT i) AS industries
RETURN count(CASE WHEN industries >= 2 THEN 1 END) AS multi_industry, count(f) AS all_named_factors;

// CQ4 사망으로 이어지지 않은 추락 사고 중 가장 높은 곳은 몇 m? — 엄격: 결과가 '부상'으로 적힌 것만
MATCH (a:Accident {is_fall_est:true, outcome_est:'부상'}) WHERE a.height_m_est IS NOT NULL
RETURN a.case_id AS case_id, a.height_m_est AS height_m, a.height_rule AS rule, a.overview AS overview
ORDER BY height_m DESC LIMIT 3;

// CQ4-b 같은 질문 — 느슨: '사망' 언급이 없는 것 전부(결과 불명 포함)
MATCH (a:Accident {is_fall_est:true}) WHERE a.outcome_est <> '사망' AND a.height_m_est IS NOT NULL
RETURN a.case_id AS case_id, a.outcome_est AS outcome, a.height_m_est AS height_m, a.overview AS overview
ORDER BY height_m DESC LIMIT 3;

// CQ5 제조업과 비제조업 사고의 사망률은 각각 몇 %이고 차이는 몇 %p인가?
MATCH (a:Accident)-[:IN_INDUSTRY]->(i:Industry)
WITH i.is_manufacturing AS mfg, a.outcome_est = '사망' AS fatal
WITH count(CASE WHEN mfg THEN 1 END) AS mfg_n, count(CASE WHEN mfg AND fatal THEN 1 END) AS mfg_deaths,
     count(CASE WHEN NOT mfg THEN 1 END) AS non_n, count(CASE WHEN NOT mfg AND fatal THEN 1 END) AS non_deaths
RETURN mfg_deaths, mfg_n, round(100.0 * mfg_deaths / mfg_n, 1) AS mfg_rate,
       non_deaths, non_n, round(100.0 * non_deaths / non_n, 1) AS non_rate,
       round(100.0 * non_deaths / non_n - 100.0 * mfg_deaths / mfg_n, 1) AS gap_pp;

// CQ5-b 같은 질문 — 결과 '불명'(사망·부상 둘 다 안 적힘)을 빼고 세면?
MATCH (a:Accident)-[:IN_INDUSTRY]->(i:Industry) WHERE a.outcome_est <> '불명'
WITH i.is_manufacturing AS mfg, a.outcome_est = '사망' AS fatal
WITH count(CASE WHEN mfg THEN 1 END) AS mfg_n, count(CASE WHEN mfg AND fatal THEN 1 END) AS mfg_deaths,
     count(CASE WHEN NOT mfg THEN 1 END) AS non_n, count(CASE WHEN NOT mfg AND fatal THEN 1 END) AS non_deaths
RETURN mfg_deaths, mfg_n, round(100.0 * mfg_deaths / mfg_n, 1) AS mfg_rate,
       non_deaths, non_n, round(100.0 * non_deaths / non_n, 1) AS non_rate,
       round(100.0 * non_deaths / non_n - 100.0 * mfg_deaths / mfg_n, 1) AS gap_pp;
