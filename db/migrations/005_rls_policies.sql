-- 005_rls_policies.sql
-- Row-Level Security (RLS) enforcing status, visibility, and product_modules (design §14, AGENTS §9).

CREATE OR REPLACE FUNCTION csk_gov.current_channel()
RETURNS text
LANGUAGE sql
STABLE
AS $$
  SELECT COALESCE(NULLIF(current_setting('app.channel', true), ''), 'production');
$$;

CREATE OR REPLACE FUNCTION csk_gov.include_drafts()
RETURNS boolean
LANGUAGE sql
STABLE
AS $$
  SELECT COALESCE(NULLIF(current_setting('app.include_drafts', true), ''), 'false') = 'true'
     AND csk_gov.current_channel() = 'staging';
$$;

CREATE OR REPLACE FUNCTION csk_gov.allowed_visibilities()
RETURNS text[]
LANGUAGE sql
STABLE
AS $$
  SELECT CASE
    WHEN NULLIF(current_setting('app.allowed_visibilities', true), '') IS NULL THEN ARRAY[]::text[]
    ELSE string_to_array(current_setting('app.allowed_visibilities', true), ',')
  END;
$$;

CREATE OR REPLACE FUNCTION csk_gov.allowed_modules()
RETURNS text[]
LANGUAGE sql
STABLE
AS $$
  SELECT CASE
    WHEN NULLIF(current_setting('app.allowed_modules', true), '') IS NULL THEN ARRAY[]::text[]
    ELSE string_to_array(current_setting('app.allowed_modules', true), ',')
  END;
$$;

-- Helper predicate for entity_versions visibility/status/module check
CREATE OR REPLACE FUNCTION csk_gov.entity_version_accessible(
  p_status csk_core.review_status,
  p_visibility csk_core.visibility,
  p_modules text[]
)
RETURNS boolean
LANGUAGE sql
STABLE
AS $$
  SELECT
    (p_status IN ('reviewed', 'published') OR csk_gov.include_drafts())
    AND (p_visibility::text = ANY(csk_gov.allowed_visibilities()))
    AND (
      cardinality(p_modules) = 0
      OR p_modules && csk_gov.allowed_modules()
    );
$$;

-- Enable & force RLS on csk_core tables
ALTER TABLE csk_core.entity_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_core.entity_versions FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_entity_versions_read ON csk_core.entity_versions;
CREATE POLICY p_entity_versions_read ON csk_core.entity_versions
  FOR SELECT
  USING (csk_gov.entity_version_accessible(status, visibility, product_modules));

ALTER TABLE csk_core.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_core.documents FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_documents_read ON csk_core.documents;
CREATE POLICY p_documents_read ON csk_core.documents
  FOR SELECT
  USING (csk_gov.entity_version_accessible(status, visibility, product_modules));

ALTER TABLE csk_core.chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_core.chunks FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_chunks_read ON csk_core.chunks;
CREATE POLICY p_chunks_read ON csk_core.chunks
  FOR SELECT
  USING (
    EXISTS (
      SELECT 1 FROM csk_core.documents d
      WHERE d.document_id = chunks.document_id
        AND d.version = chunks.doc_version
    )
  );

ALTER TABLE csk_core.translations ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_core.translations FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_translations_read ON csk_core.translations;
CREATE POLICY p_translations_read ON csk_core.translations
  FOR SELECT
  USING (
    EXISTS (
      SELECT 1 FROM csk_core.entity_versions ev
      WHERE ev.entity_id = translations.entity_id
        AND ev.version = translations.version
    )
  );

-- Enable & force RLS on csk_logic tables keyed by entity_versions
ALTER TABLE csk_logic.capabilities ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_logic.capabilities FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS p_capabilities_read ON csk_logic.capabilities;
CREATE POLICY p_capabilities_read ON csk_logic.capabilities
  FOR SELECT
  USING (
    EXISTS (
      SELECT 1 FROM csk_core.entity_versions ev
      WHERE ev.entity_id = capabilities.entity_id
        AND ev.version = capabilities.version
    )
  );

ALTER TABLE csk_logic.rules ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_logic.rules FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS p_rules_read ON csk_logic.rules;
CREATE POLICY p_rules_read ON csk_logic.rules
  FOR SELECT
  USING (
    EXISTS (
      SELECT 1 FROM csk_core.entity_versions ev
      WHERE ev.entity_id = rules.entity_id
        AND ev.version = rules.version
    )
  );

ALTER TABLE csk_logic.diagnostics ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_logic.diagnostics FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS p_diagnostics_read ON csk_logic.diagnostics;
CREATE POLICY p_diagnostics_read ON csk_logic.diagnostics
  FOR SELECT
  USING (
    EXISTS (
      SELECT 1 FROM csk_core.entity_versions ev
      WHERE ev.entity_id = diagnostics.entity_id
        AND ev.version = diagnostics.version
    )
  );

ALTER TABLE csk_logic.goals ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_logic.goals FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS p_goals_read ON csk_logic.goals;
CREATE POLICY p_goals_read ON csk_logic.goals
  FOR SELECT
  USING (
    EXISTS (
      SELECT 1 FROM csk_core.entity_versions ev
      WHERE ev.entity_id = goals.entity_id
        AND ev.version = goals.version
    )
  );

ALTER TABLE csk_logic.methods ENABLE ROW LEVEL SECURITY;
ALTER TABLE csk_logic.methods FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS p_methods_read ON csk_logic.methods;
CREATE POLICY p_methods_read ON csk_logic.methods
  FOR SELECT
  USING (
    EXISTS (
      SELECT 1 FROM csk_core.entity_versions ev
      WHERE ev.entity_id = methods.entity_id
        AND ev.version = methods.version
    )
  );
