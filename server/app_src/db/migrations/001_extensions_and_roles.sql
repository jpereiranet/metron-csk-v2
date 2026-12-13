-- 001_extensions_and_roles.sql
-- Enable required PostgreSQL 17 extensions and create non-superuser service role.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS btree_gin;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'csk_service') THEN
    CREATE ROLE csk_service NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOLOGIN;
  END IF;
END
$$;
