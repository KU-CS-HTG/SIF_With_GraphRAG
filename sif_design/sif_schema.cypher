// SIF 스키마 v2 — sif_ontology.ttl에서 schema_from_ontology로 만든 것 (역량 질문 5개 기준)
CREATE CONSTRAINT accident_key IF NOT EXISTS FOR (n:Accident) REQUIRE n.case_id IS UNIQUE;
CREATE CONSTRAINT industry_key IF NOT EXISTS FOR (n:Industry) REQUIRE n.industry_name IS UNIQUE;
CREATE CONSTRAINT agent_key IF NOT EXISTS FOR (n:Agent) REQUIRE n.agent_name IS UNIQUE;
CREATE CONSTRAINT risk_factor_key IF NOT EXISTS FOR (n:RiskFactor) REQUIRE n.factor_id IS UNIQUE;
CREATE INDEX accident_outcome IF NOT EXISTS FOR (n:Accident) ON (n.outcome_est);
CREATE INDEX accident_fall IF NOT EXISTS FOR (n:Accident) ON (n.is_fall_est);
