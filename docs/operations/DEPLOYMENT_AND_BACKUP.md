# Metron CSK v2 — Operational Runbook (Deployment, Backup, Restore & Hardening)

## 1. Environment & Database Migrations

1. Configure `.env` (git-ignored) with:
   - `DATABASE_URL` (PostgreSQL 17 with `vector`, `pg_trgm`, `unaccent`)
   - `METRON_CSK_AUTH_SECRET` (high-entropy HMAC signing secret)
2. Activate the `metron-csk-v2` conda environment and apply numbered migrations (`db/migrations/001..006`):
   ```powershell
   conda run -n metron-csk-v2 python -m metron_csk.store.migrate
   ```

## 2. Publishing Releases

1. Validate and atomically publish a release bundle:
   - Staging/production bundles are validated by `metron_csk.store.validator.validate_release_bundle`.
   - Production only serves entities with `status IN ('reviewed', 'published')` and verified `CLM-*` grounding.

## 3. Running the HTTP API & MCP Server

- **HTTP API (FastAPI + Uvicorn):**
  - `GET /v1/health` (unauthenticated health + `release_id`)
  - `POST /v1/auth/login` -> Bearer token
  - `POST /v1/tools/{tool_name}` (requires Bearer token; enforces rate limit `429` and RLS `ExposureContext`).
- **MCP Server:** `metron_csk.mcp.create_mcp_server(engine, identity_provider)` exposes all 16 `csk_*` tools.

## 4. Key Rotation

1. Add the new key as primary via `AuthManager(secret_keys=[new_key, old_key])` or `auth_manager.rotate_key(new_key)`.
2. Wait one token TTL window (`token_ttl_seconds`, default 3600 s) so active tokens expire naturally.
3. Call `auth_manager.retire_old_keys()` or remove `old_key` from configuration.

## 5. `csk_gov.access_log` Partitioning & Retention

Migration `006_access_log_retention.sql` installs:
- `csk_gov.ensure_access_log_partition(target_month date)` — pre-creates `access_log_YYYY_MM`.
- `csk_gov.drop_expired_access_log_partitions(retain_months int)` — drops partitions older than `retain_months`.

Python helpers live in `metron_csk.store.retention`.

## 6. Backup & Restore

- **Backup (custom compressed archive):**
  ```powershell
  pg_dump "$env:DATABASE_URL" --format=custom --no-owner --file="metron_csk_$(Get-Date -Format yyyyMMdd_HHmm).dump"
  ```
- **Restore (into clean PostgreSQL 17 database with extensions enabled):**
  ```powershell
  pg_restore --dbname="$env:DATABASE_URL" --clean --if-exists --no-owner "metron_csk_YYYYMMDD_HHMM.dump"
  ```
- **Post-restore verification:** run `conda run -n metron-csk-v2 python -m pytest tests/test_store_postgres.py -q`.
