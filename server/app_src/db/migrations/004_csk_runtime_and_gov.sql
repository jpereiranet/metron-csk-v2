-- 004_csk_runtime_and_gov.sql
-- Append-only runtime execution trace tables and governance/audit tables.

CREATE SCHEMA IF NOT EXISTS csk_runtime;
CREATE SCHEMA IF NOT EXISTS csk_gov;

-- Governance: users, clients, entitlements, monthly-partitioned access_log
CREATE TABLE IF NOT EXISTS csk_gov.users (
  user_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  subject      text NOT NULL UNIQUE,
  display_name text NOT NULL,
  role         text NOT NULL CHECK (role IN ('agent', 'curator', 'publisher', 'admin')),
  active       boolean NOT NULL DEFAULT true,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS csk_gov.clients (
  client_id          text PRIMARY KEY,
  description        text NOT NULL,
  allowed_visibility text[] NOT NULL DEFAULT ARRAY['public'],
  active             boolean NOT NULL DEFAULT true,
  created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS csk_gov.entitlements (
  client_id      text NOT NULL REFERENCES csk_gov.clients(client_id),
  product_module text NOT NULL,
  granted_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (client_id, product_module)
);

CREATE TABLE IF NOT EXISTS csk_gov.access_log (
  log_id           bigint GENERATED ALWAYS AS IDENTITY,
  accessed_at      timestamptz NOT NULL DEFAULT now(),
  user_id          uuid NOT NULL,
  client_id        text NOT NULL,
  session_id       uuid,
  tool_name        text NOT NULL,
  entity_ids       text[] NOT NULL DEFAULT '{}',
  exposure_applied text NOT NULL,
  duration_ms      int,
  PRIMARY KEY (log_id, accessed_at)
) PARTITION BY RANGE (accessed_at);

CREATE TABLE IF NOT EXISTS csk_gov.access_log_default
  PARTITION OF csk_gov.access_log DEFAULT;

-- Runtime: append-only tables
CREATE TABLE IF NOT EXISTS csk_runtime.sessions (
  session_id        uuid PRIMARY KEY,
  user_id           uuid NOT NULL REFERENCES csk_gov.users(user_id),
  client_id         text NOT NULL REFERENCES csk_gov.clients(client_id),
  agent_id          text,
  app_id            text NOT NULL,
  app_version       text NOT NULL,
  capability_digest text NOT NULL,
  release_id        text NOT NULL REFERENCES csk_core.releases(release_id),
  autonomy_level    int NOT NULL,
  started_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS csk_runtime.facts (
  session_id   uuid NOT NULL REFERENCES csk_runtime.sessions(session_id),
  seq          bigint GENERATED ALWAYS AS IDENTITY,
  var_name     text NOT NULL REFERENCES csk_logic.state_vars(var_name),
  value        jsonb NOT NULL,
  source       text,
  evidence_ref text,
  observed_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_id, seq)
);

CREATE TABLE IF NOT EXISTS csk_runtime.plans (
  plan_id        uuid PRIMARY KEY,
  session_id     uuid NOT NULL REFERENCES csk_runtime.sessions(session_id),
  method_id      text NOT NULL,
  method_version text NOT NULL,
  release_id     text NOT NULL REFERENCES csk_core.releases(release_id),
  plan           jsonb NOT NULL,
  plan_hash      text NOT NULL,
  verdict        text NOT NULL CHECK (verdict IN ('valid', 'invalid', 'inconclusive')),
  verdict_detail jsonb NOT NULL DEFAULT '{}',
  created_at     timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (method_id, method_version) REFERENCES csk_logic.methods(entity_id, version),
  UNIQUE (release_id, plan_hash, session_id)
);

CREATE TABLE IF NOT EXISTS csk_runtime.evaluations (
  eval_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  session_id   uuid NOT NULL REFERENCES csk_runtime.sessions(session_id),
  plan_id      uuid REFERENCES csk_runtime.plans(plan_id),
  rule_id      text NOT NULL,
  rule_version text NOT NULL,
  result       text NOT NULL CHECK (result IN ('true', 'false', 'unknown', 'error')),
  inputs       jsonb NOT NULL,
  outcome      text NOT NULL,
  evaluated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (rule_id, rule_version) REFERENCES csk_logic.rules(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_runtime.step_runs (
  plan_id           uuid NOT NULL REFERENCES csk_runtime.plans(plan_id),
  step_id           text NOT NULL,
  attempt           int NOT NULL,
  capability_id     text NOT NULL,
  args              jsonb NOT NULL DEFAULT '{}',
  result_summary    jsonb NOT NULL DEFAULT '{}',
  error_code        text,
  state_after       jsonb NOT NULL DEFAULT '{}',
  acceptance_result text,
  started_at        timestamptz NOT NULL,
  ended_at          timestamptz,
  PRIMARY KEY (plan_id, step_id, attempt)
);

CREATE TABLE IF NOT EXISTS csk_runtime.outcomes (
  plan_id       uuid PRIMARY KEY REFERENCES csk_runtime.plans(plan_id),
  final_status  text NOT NULL,
  artifacts     jsonb NOT NULL DEFAULT '{}',
  quality       jsonb NOT NULL DEFAULT '{}',
  user_feedback text,
  reported_at   timestamptz NOT NULL DEFAULT now()
);

-- Service role permissions: read knowledge/logic, append-only runtime & access_log
GRANT USAGE ON SCHEMA csk_core, csk_logic, csk_runtime, csk_gov TO csk_service;

GRANT SELECT ON ALL TABLES IN SCHEMA csk_core TO csk_service;
GRANT SELECT ON ALL TABLES IN SCHEMA csk_logic TO csk_service;
GRANT SELECT ON csk_gov.users, csk_gov.clients, csk_gov.entitlements TO csk_service;

GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA csk_runtime TO csk_service;
GRANT SELECT, INSERT ON csk_gov.access_log TO csk_service;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA csk_runtime TO csk_service;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA csk_gov TO csk_service;

REVOKE UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA csk_runtime FROM PUBLIC, csk_service;
REVOKE UPDATE, DELETE, TRUNCATE ON csk_gov.access_log FROM PUBLIC, csk_service;
