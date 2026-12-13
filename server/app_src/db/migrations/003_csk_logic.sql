-- 003_csk_logic.sql
-- Symbolic knowledge layer: closed state vocabulary, capabilities, rules, diagnostics, goals, methods.

CREATE SCHEMA IF NOT EXISTS csk_logic;

CREATE TABLE IF NOT EXISTS csk_logic.state_vars (
  var_name    text PRIMARY KEY CHECK (var_name ~ '^[a-z][a-z0-9_.]*$'),
  entity_id   text REFERENCES csk_core.entities(entity_id),
  value_type  text NOT NULL CHECK (
    value_type IN ('bool', 'int', 'float', 'enum', 'string', 'path', 'list', 'object')
  ),
  enum_values text[],
  unit        text,
  min_value   float8,
  max_value   float8,
  scope       text CHECK (scope IN ('session', 'capture', 'dataset', 'model', 'profile', 'global')),
  source      text CHECK (source IN ('app_state', 'tool_output', 'user_input', 'derived', 'config')),
  CHECK (value_type <> 'enum' OR (enum_values IS NOT NULL AND cardinality(enum_values) > 0)),
  CHECK (value_type = 'enum' OR enum_values IS NULL),
  CHECK (min_value IS NULL OR max_value IS NULL OR min_value <= max_value)
);

CREATE TABLE IF NOT EXISTS csk_logic.capabilities (
  entity_id         text NOT NULL,
  version           text NOT NULL,
  app_id            text NOT NULL,
  tool_name         text NOT NULL,
  app_version_range text NOT NULL,
  input_schema      jsonb NOT NULL,
  output_schema     jsonb NOT NULL,
  autonomy          text NOT NULL CHECK (autonomy IN ('read_only', 'reversible', 'irreversible', 'user_gate')),
  idempotent        boolean NOT NULL,
  est_cost          text,
  PRIMARY KEY (entity_id, version),
  UNIQUE (app_id, tool_name, version),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.cap_reads_writes (
  cap_entity  text NOT NULL,
  cap_version text NOT NULL,
  var_name    text NOT NULL REFERENCES csk_logic.state_vars(var_name),
  mode        text NOT NULL CHECK (mode IN ('reads', 'requires', 'writes', 'clears')),
  PRIMARY KEY (cap_entity, cap_version, var_name, mode),
  FOREIGN KEY (cap_entity, cap_version) REFERENCES csk_logic.capabilities(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.cap_outputs (
  cap_entity  text NOT NULL,
  cap_version text NOT NULL,
  json_path   text NOT NULL,
  var_name    text NOT NULL REFERENCES csk_logic.state_vars(var_name),
  metric_id   text REFERENCES csk_core.entities(entity_id),
  PRIMARY KEY (cap_entity, cap_version, json_path),
  FOREIGN KEY (cap_entity, cap_version) REFERENCES csk_logic.capabilities(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.cap_errors (
  cap_entity  text NOT NULL,
  cap_version text NOT NULL,
  error_code  text NOT NULL,
  meaning     text NOT NULL,
  remedy      jsonb,
  PRIMARY KEY (cap_entity, cap_version, error_code),
  FOREIGN KEY (cap_entity, cap_version) REFERENCES csk_logic.capabilities(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.rules (
  entity_id        text NOT NULL,
  version          text NOT NULL,
  scope            text NOT NULL CHECK (
    scope IN ('applicability', 'precondition', 'acceptance', 'compliance', 'interpretation', 'safety')
  ),
  predicate        jsonb NOT NULL,
  on_true          text NOT NULL,
  on_false         text NOT NULL,
  on_unknown       text NOT NULL DEFAULT 'block' CHECK (on_unknown IN ('block', 'warn', 'ask', 'ignore')),
  severity         text NOT NULL CHECK (severity IN ('info', 'warn', 'error', 'block')),
  message_key      text NOT NULL,
  message_template text NOT NULL,
  std_entity       text REFERENCES csk_core.entities(entity_id),
  PRIMARY KEY (entity_id, version),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions(entity_id, version),
  CHECK (scope NOT IN ('safety', 'compliance') OR on_unknown IN ('block', 'ask'))
);

CREATE TABLE IF NOT EXISTS csk_logic.rule_vars (
  rule_entity  text NOT NULL,
  rule_version text NOT NULL,
  var_name     text NOT NULL REFERENCES csk_logic.state_vars(var_name),
  PRIMARY KEY (rule_entity, rule_version, var_name),
  FOREIGN KEY (rule_entity, rule_version) REFERENCES csk_logic.rules(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.rule_grounds (
  rule_entity  text NOT NULL,
  rule_version text NOT NULL,
  claim_id     text NOT NULL REFERENCES csk_core.claims(claim_id),
  PRIMARY KEY (rule_entity, rule_version, claim_id),
  FOREIGN KEY (rule_entity, rule_version) REFERENCES csk_logic.rules(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.diagnostics (
  entity_id             text NOT NULL,
  version               text NOT NULL,
  symptoms              jsonb NOT NULL,
  causes                jsonb NOT NULL,
  discriminating_checks jsonb NOT NULL,
  remedies              jsonb NOT NULL,
  PRIMARY KEY (entity_id, version),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.goals (
  entity_id        text NOT NULL,
  version          text NOT NULL,
  app_id           text NOT NULL,
  intent_keywords  text[] NOT NULL DEFAULT '{}',
  example_requests text[] NOT NULL DEFAULT '{}',
  required_context jsonb NOT NULL DEFAULT '{}',
  output_kinds     text[] NOT NULL DEFAULT '{}',
  PRIMARY KEY (entity_id, version),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.methods (
  entity_id       text NOT NULL,
  version         text NOT NULL,
  goal_entity     text NOT NULL REFERENCES csk_core.entities(entity_id),
  applicability   jsonb NOT NULL,
  exclusions      jsonb NOT NULL DEFAULT '[]',
  origin          text NOT NULL CHECK (origin IN ('mined', 'curated', 'agent_validated')),
  min_autonomy    text,
  report_template text REFERENCES csk_core.entities(entity_id),
  confidence      jsonb NOT NULL DEFAULT '{}',
  PRIMARY KEY (entity_id, version),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.method_steps (
  method_entity     text NOT NULL,
  method_version    text NOT NULL,
  step_id           text NOT NULL,
  step_kind         text NOT NULL CHECK (
    step_kind IN ('capability', 'user_gate', 'decision', 'sub_method', 'checkpoint')
  ),
  intent            text NOT NULL,
  capability_any_of text[] NOT NULL DEFAULT '{}',
  default_args      jsonb NOT NULL DEFAULT '{}',
  arg_bindings      jsonb NOT NULL DEFAULT '{}',
  guard             jsonb,
  optional          boolean NOT NULL DEFAULT false,
  effects           jsonb NOT NULL DEFAULT '[]',
  acceptance        jsonb,
  on_fail           jsonb,
  PRIMARY KEY (method_entity, method_version, step_id),
  FOREIGN KEY (method_entity, method_version) REFERENCES csk_logic.methods(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_logic.method_edges (
  method_entity  text NOT NULL,
  method_version text NOT NULL,
  src_step       text NOT NULL,
  dst_step       text NOT NULL,
  condition      jsonb,
  edge_kind      text NOT NULL CHECK (edge_kind IN ('seq', 'branch', 'loop', 'fallback')),
  PRIMARY KEY (method_entity, method_version, src_step, dst_step, edge_kind),
  FOREIGN KEY (method_entity, method_version, src_step)
    REFERENCES csk_logic.method_steps(method_entity, method_version, step_id),
  FOREIGN KEY (method_entity, method_version, dst_step)
    REFERENCES csk_logic.method_steps(method_entity, method_version, step_id)
);
