# Metron CSK v2 — Coolify Server Deployment (`server/`)

Self-contained Docker build directory for deploying the Metron CSK v2 HTTP API alongside PostgreSQL 17 under Coolify.

## Coolify Configuration

- **Build Pack:** `Dockerfile` (or `Docker Compose` using `docker-compose.yml`)
- **Base Directory:** `/server`
- **Port:** `8000`
- **Healthcheck:** `GET /v1/health`

## Required Environment Variables

- `DATABASE_URL`: PostgreSQL 17 DSN (`postgresql://...`)
- `METRON_CSK_AUTH_SECRET`: HMAC-SHA256 signing secret (or `METRON_CSK_AUTH_SECRETS` comma-separated during key rotation)
- `METRON_CSK_CHANNEL`: `production` (default)
- `METRON_CSK_RATE_LIMIT`: requests/minute per `client_id:user` (default `120`)

## Provisioning Users & Clients

Inside the container or from the repo environment:

```bash
python -m metron_csk.api.cli_users \
  --subject jose \
  --display-name "Jose Lab" \
  --role admin \
  --client-id desktop_lab
```

## Syncing `server/app_src/`

Whenever `src/metron_csk`, `knowledge/`, `db/migrations/`, or `schemas/` changes, refresh the self-contained build context:

```powershell
conda run -n metron-csk-v2 python scripts/sync_server_context.py
```
