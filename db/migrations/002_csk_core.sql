-- 002_csk_core.sql
-- Core knowledge schema: entities, immutable versions, releases, relations, documents, claims, i18n.

CREATE SCHEMA IF NOT EXISTS csk_core;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_type t
    JOIN pg_namespace n ON n.oid = t.typnamespace
    WHERE n.nspname = 'csk_core' AND t.typname = 'entity_kind'
  ) THEN
    CREATE TYPE csk_core.entity_kind AS ENUM (
      'app', 'capability', 'variable', 'metric', 'algorithm', 'parameter', 'transform',
      'rule', 'standard', 'diagnostic', 'goal', 'method', 'report_template',
      'source', 'document', 'claim', 'experiment', 'evidence'
    );
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t
    JOIN pg_namespace n ON n.oid = t.typnamespace
    WHERE n.nspname = 'csk_core' AND t.typname = 'review_status'
  ) THEN
    CREATE TYPE csk_core.review_status AS ENUM (
      'draft', 'in_review', 'reviewed', 'published', 'deprecated'
    );
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t
    JOIN pg_namespace n ON n.oid = t.typnamespace
    WHERE n.nspname = 'csk_core' AND t.typname = 'visibility'
  ) THEN
    CREATE TYPE csk_core.visibility AS ENUM ('public', 'licensed', 'internal');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t
    JOIN pg_namespace n ON n.oid = t.typnamespace
    WHERE n.nspname = 'csk_core' AND t.typname = 'exposure'
  ) THEN
    CREATE TYPE csk_core.exposure AS ENUM ('full', 'bounded', 'decision_only', 'eval_only');
  END IF;
END
$$;

CREATE OR REPLACE FUNCTION csk_core.immutable_unaccent(input_text text)
RETURNS text
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
STRICT
AS $$
  SELECT public.unaccent('public.unaccent', input_text);
$$;

CREATE OR REPLACE FUNCTION csk_core.sha256_hex(input_text text)
RETURNS text
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
STRICT
AS $$
  SELECT encode(public.digest(convert_to(input_text, 'UTF8'), 'sha256'), 'hex');
$$;

-- Stable entity identity
CREATE TABLE IF NOT EXISTS csk_core.entities (
  entity_id  text PRIMARY KEY CHECK (entity_id ~ '^[A-Z]{3}-[0-9]{6}$'),
  kind       csk_core.entity_kind NOT NULL,
  slug       text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Immutable entity versions (canonical language + structured body)
CREATE TABLE IF NOT EXISTS csk_core.entity_versions (
  entity_id       text NOT NULL REFERENCES csk_core.entities(entity_id),
  version         text NOT NULL,
  canonical_lang  text NOT NULL DEFAULT 'en' CHECK (canonical_lang ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  status          csk_core.review_status NOT NULL,
  visibility      csk_core.visibility NOT NULL,
  exposure        csk_core.exposure NOT NULL,
  app_ids         text[] NOT NULL DEFAULT '{}',
  product_modules text[] NOT NULL DEFAULT '{}',
  domains         text[] NOT NULL DEFAULT '{}',
  label           text NOT NULL,
  summary         text NOT NULL,
  body            jsonb NOT NULL,
  body_sha256     text NOT NULL CHECK (body_sha256 ~ '^[0-9a-f]{64}$'),
  review          jsonb NOT NULL,
  ip_clearance    text NOT NULL,
  search_text     text GENERATED ALWAYS AS (
    csk_core.immutable_unaccent(label || ' ' || summary)
  ) STORED,
  fts_en          tsvector GENERATED ALWAYS AS (
    to_tsvector('english', csk_core.immutable_unaccent(label || ' ' || summary))
  ) STORED,
  embedding       vector(1024),
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (entity_id, version)
);

CREATE INDEX IF NOT EXISTS idx_entity_versions_embedding
  ON csk_core.entity_versions USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_entity_versions_fts_en
  ON csk_core.entity_versions USING gin (fts_en);
CREATE INDEX IF NOT EXISTS idx_entity_versions_trgm
  ON csk_core.entity_versions USING gin (search_text gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_entity_versions_app_ids
  ON csk_core.entity_versions USING gin (app_ids);
CREATE INDEX IF NOT EXISTS idx_entity_versions_modules
  ON csk_core.entity_versions USING gin (product_modules);

CREATE OR REPLACE FUNCTION csk_core.prevent_version_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION 'csk_core.entity_versions is immutable (attempted % on % v%)',
    TG_OP, OLD.entity_id, OLD.version;
END;
$$;

DROP TRIGGER IF EXISTS trg_entity_versions_immutable ON csk_core.entity_versions;
CREATE TRIGGER trg_entity_versions_immutable
  BEFORE UPDATE OR DELETE ON csk_core.entity_versions
  FOR EACH ROW EXECUTE FUNCTION csk_core.prevent_version_mutation();

-- Releases and channel pointers
CREATE TABLE IF NOT EXISTS csk_core.releases (
  release_id        text PRIMARY KEY,
  channel           text NOT NULL CHECK (channel IN ('staging', 'production', 'archived')),
  git_sha           text,
  manifest_sha256   text NOT NULL,
  capability_digest text,
  created_at        timestamptz NOT NULL DEFAULT now(),
  published_at      timestamptz
);

CREATE TABLE IF NOT EXISTS csk_core.release_members (
  release_id text NOT NULL REFERENCES csk_core.releases(release_id) ON DELETE CASCADE,
  entity_id  text NOT NULL,
  version    text NOT NULL,
  PRIMARY KEY (release_id, entity_id),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions(entity_id, version)
);

CREATE TABLE IF NOT EXISTS csk_core.channel_pointers (
  channel    text PRIMARY KEY CHECK (channel IN ('staging', 'production')),
  release_id text NOT NULL REFERENCES csk_core.releases(release_id),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS csk_core.relations (
  release_id text NOT NULL,
  src_id     text NOT NULL,
  rel_type   text NOT NULL,
  dst_id     text NOT NULL,
  attrs      jsonb NOT NULL DEFAULT '{}',
  PRIMARY KEY (release_id, src_id, rel_type, dst_id),
  FOREIGN KEY (release_id, src_id) REFERENCES csk_core.release_members(release_id, entity_id) ON DELETE CASCADE,
  FOREIGN KEY (release_id, dst_id) REFERENCES csk_core.release_members(release_id, entity_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_relations_dst
  ON csk_core.relations (release_id, dst_id, rel_type);

-- Documents, chunks, and operational claims
CREATE TABLE IF NOT EXISTS csk_core.documents (
  document_id        text NOT NULL,
  version            text NOT NULL,
  layer              text NOT NULL CHECK (layer IN ('L2', 'L3', 'L4')),
  doc_type           text NOT NULL,
  canonical_lang     text NOT NULL DEFAULT 'en' CHECK (canonical_lang ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  status             csk_core.review_status NOT NULL DEFAULT 'draft',
  visibility         csk_core.visibility NOT NULL DEFAULT 'public',
  product_modules    text[] NOT NULL DEFAULT '{}',
  source_id          text,
  verification_level text NOT NULL,
  frontmatter        jsonb NOT NULL,
  PRIMARY KEY (document_id, version)
);

CREATE TABLE IF NOT EXISTS csk_core.chunks (
  chunk_id            text PRIMARY KEY,
  document_id         text NOT NULL,
  doc_version         text NOT NULL,
  anchor_id           text NOT NULL,
  language            text NOT NULL CHECK (language ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  translation_of      text REFERENCES csk_core.chunks(chunk_id),
  translated_from_sha text,
  heading             text,
  ordinal             int NOT NULL,
  content             text NOT NULL,
  content_sha256      text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  printed_locator     text,
  fts                 tsvector,
  embedding           vector(1024),
  FOREIGN KEY (document_id, doc_version) REFERENCES csk_core.documents(document_id, version)
);

CREATE INDEX IF NOT EXISTS idx_chunks_embedding
  ON csk_core.chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_chunks_fts
  ON csk_core.chunks USING gin (fts);

CREATE TABLE IF NOT EXISTS csk_core.claims (
  claim_id           text PRIMARY KEY CHECK (claim_id ~ '^CLM-[0-9]{6}$'),
  chunk_id           text REFERENCES csk_core.chunks(chunk_id),
  claim_kind         text NOT NULL CHECK (
    claim_kind IN ('threshold', 'convention', 'precondition', 'limitation', 'definition', 'procedure_hint')
  ),
  canonical_lang     text NOT NULL DEFAULT 'en' CHECK (canonical_lang ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  statement          text NOT NULL,
  formal             jsonb,
  locator            text NOT NULL,
  verification_level text NOT NULL CHECK (verification_level IN ('pending_visual_check', 'verified'))
);

-- i18n: derived translations, glossary, aliases, staleness views
CREATE TABLE IF NOT EXISTS csk_core.translations (
  entity_id           text NOT NULL,
  version             text NOT NULL,
  field               text NOT NULL,
  lang                text NOT NULL CHECK (lang ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  text                text NOT NULL,
  translated_from_sha text NOT NULL CHECK (translated_from_sha ~ '^[0-9a-f]{64}$'),
  method              text NOT NULL CHECK (method IN ('human', 'machine_reviewed', 'machine_draft')),
  reviewer            text,
  reviewed_at         timestamptz,
  glossary_version    text NOT NULL,
  fts                 tsvector,
  embedding           vector(1024),
  PRIMARY KEY (entity_id, version, field, lang),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions(entity_id, version)
);

CREATE INDEX IF NOT EXISTS idx_translations_fts
  ON csk_core.translations USING gin (fts);
CREATE INDEX IF NOT EXISTS idx_translations_embedding
  ON csk_core.translations USING hnsw (embedding vector_cosine_ops);

CREATE OR REPLACE VIEW csk_core.v_field_hashes
WITH (security_invoker = true) AS
SELECT
  ev.entity_id,
  ev.version,
  'label'::text AS field,
  csk_core.sha256_hex(ev.label) AS field_sha
FROM csk_core.entity_versions ev
UNION ALL
SELECT
  ev.entity_id,
  ev.version,
  'summary'::text AS field,
  csk_core.sha256_hex(ev.summary) AS field_sha
FROM csk_core.entity_versions ev
UNION ALL
SELECT
  ev.entity_id,
  ev.version,
  'message_template'::text AS field,
  csk_core.sha256_hex(ev.body->>'message_template') AS field_sha
FROM csk_core.entity_versions ev
WHERE ev.body ? 'message_template'
UNION ALL
SELECT
  ev.entity_id,
  ev.version,
  kv.key AS field,
  csk_core.sha256_hex(kv.value) AS field_sha
FROM csk_core.entity_versions ev,
LATERAL jsonb_each_text(COALESCE(ev.body->'i18n_fields', '{}'::jsonb)) AS kv(key, value);

CREATE OR REPLACE VIEW csk_core.v_translation_state
WITH (security_invoker = true) AS
SELECT
  t.*,
  v.field_sha AS current_source_sha,
  (v.field_sha IS NULL OR t.translated_from_sha <> v.field_sha) AS stale
FROM csk_core.translations t
LEFT JOIN csk_core.v_field_hashes v
  USING (entity_id, version, field);

CREATE TABLE IF NOT EXISTS csk_core.glossary (
  term_id    text NOT NULL,
  entity_id  text REFERENCES csk_core.entities(entity_id),
  lang       text NOT NULL CHECK (lang ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  term       text NOT NULL,
  kind       text NOT NULL CHECK (kind IN ('preferred', 'alias', 'deprecated', 'abbreviation')),
  definition text,
  PRIMARY KEY (term_id, lang, term)
);

CREATE INDEX IF NOT EXISTS idx_glossary_term_trgm
  ON csk_core.glossary USING gin (term gin_trgm_ops);

CREATE TABLE IF NOT EXISTS csk_core.aliases (
  entity_id text NOT NULL REFERENCES csk_core.entities(entity_id),
  lang      text NOT NULL CHECK (lang ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  alias     text NOT NULL,
  PRIMARY KEY (entity_id, lang, alias)
);

-- Live release view: production never serves draft/in_review/deprecated
CREATE OR REPLACE VIEW csk_core.v_live
WITH (security_invoker = true) AS
SELECT
  cp.channel,
  cp.release_id,
  e.kind,
  e.slug,
  ev.*
FROM csk_core.channel_pointers cp
JOIN csk_core.releases r ON r.release_id = cp.release_id
JOIN csk_core.release_members rm ON rm.release_id = r.release_id
JOIN csk_core.entity_versions ev ON ev.entity_id = rm.entity_id AND ev.version = rm.version
JOIN csk_core.entities e ON e.entity_id = ev.entity_id
WHERE cp.channel <> 'production'
   OR ev.status IN ('reviewed', 'published');
