-- 008_runtime_experience.sql
-- K5 experience (roadmap MP9, ADR 0014): closed vocabularies for what step_runs and outcomes record, and an
-- insert-only table for the revision proposals that recorded runs produce.

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'csk_runtime.step_runs'::regclass AND conname = 'step_runs_acceptance_result_check'
  ) THEN
    ALTER TABLE csk_runtime.step_runs
      ADD CONSTRAINT step_runs_acceptance_result_check
      CHECK (acceptance_result IS NULL OR acceptance_result IN ('passed', 'failed', 'not_applicable'));
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'csk_runtime.outcomes'::regclass AND conname = 'outcomes_final_status_check'
  ) THEN
    ALTER TABLE csk_runtime.outcomes
      ADD CONSTRAINT outcomes_final_status_check
      CHECK (final_status IN ('completed', 'failed', 'abandoned'));
  END IF;
END
$$;

CREATE TABLE IF NOT EXISTS csk_runtime.revision_proposals (
  proposal_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  method_id      text NOT NULL,
  method_version text NOT NULL,
  kind           text NOT NULL CHECK (kind IN ('make_optional', 'add_step', 'review_order')),
  tool           text,
  runs           int NOT NULL CHECK (runs > 0),
  occurrences    int NOT NULL CHECK (occurrences > 0 AND occurrences <= runs),
  created_at     timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (method_id, method_version) REFERENCES csk_logic.methods(entity_id, version)
);

-- The same finding over the same number of runs is one proposal, however often the analysis is repeated.
CREATE UNIQUE INDEX IF NOT EXISTS revision_proposals_dedupe
  ON csk_runtime.revision_proposals (method_id, method_version, kind, COALESCE(tool, ''), runs);

GRANT SELECT, INSERT ON csk_runtime.revision_proposals TO csk_service;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA csk_runtime TO csk_service;
REVOKE UPDATE, DELETE, TRUNCATE ON csk_runtime.revision_proposals FROM PUBLIC, csk_service;
