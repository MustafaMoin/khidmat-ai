> **December 27 release update** — Vercel production now runs on Neon PostgreSQL with private admin access and fixture accounts disabled. Earlier preview details below are historical. The delivery endpoint requires the recipient’s `handover_code`. See the [current walkthrough](demo/Khidmat-AI-Karachi.mp4) and [README](README.md).

# Deployment Guide

## Option 1 — Local Python (Zero Dependencies)

### Windows (PowerShell)
```powershell
$env:DEMO_MODE="1"
python app.py
```

### macOS / Linux
```bash
DEMO_MODE=1 python3 app.py
```

For production-mode local testing without demo accounts:
```bash
APP_ENV=production ADMIN_PASSWORD="ReplaceWithStrongPassword!2026" SECURE_COOKIE=0 HOST=127.0.0.1 python3 app.py
```
*(Set `SECURE_COOKIE=1` whenever serving behind HTTPS.)*

## Option 2 — Docker / Docker Compose (Recommended for Linux Hosting)

1. Copy `.env.example` to `.env` and fill required secrets:
   - `APP_ENV=production`
   - `DEMO_MODE=0`
   - `SEED_DEMO_DATA=0`
   - `SECURE_COOKIE=1`
   - `ADMIN_PASSWORD=<strong-12+-char-password>`
   - `ALLOWED_HOSTS=your-domain.example`
   - `TRUST_PROXY=1` (when behind Nginx / Caddy / cloud load balancer)
   - `GEMINI_API_KEY=<optional>`
2. Launch:
```bash
docker compose up --build -d
```
The container runs as non-root user `app`, mounts persistent volume `khidmat_data:/data`, runs a read-only root filesystem, enforces `no-new-privileges`, serves via **Gunicorn** (`khidmat.wsgi:application`), and exposes `/api/health` for Docker `HEALTHCHECK`.

> **Environment note:** Docker Engine daemon was not running on this build workstation, so container build verification should be run in CI or on a host with Docker Desktop/Engine active.

## Option 3 — Linux VM with Reverse Proxy (Gunicorn + Caddy/Nginx)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-prod.txt
export APP_ENV=production SECURE_COOKIE=1 TRUST_PROXY=1 KHIDMAT_DB=/var/lib/khidmat/khidmat.db
gunicorn --workers 2 --threads 4 --bind 127.0.0.1:8000 khidmat.wsgi:application
```
Terminate TLS (HTTPS) in Caddy or Nginx and forward `Host`, `X-Forwarded-For`, and `X-Forwarded-Proto`.

## Option 4 — Vercel (Live Serverless Hackathon Preview)

**Live URL:** `https://khidmat-ai-blue.vercel.app` (project `mustafamoin67-9659/khidmat-ai`, Python runtime `iad1`).

Included files: `vercel.json` (rewrites via `?__khidmat_path=$1` restored cleanly in `api/index.py`), `api/index.py`, `.vercelignore`, and `requirements.txt` (zero mandatory dependencies).

To redeploy updates via CLI:
```bash
vercel deploy --prod --yes
```
Optional Environment Variables (**Project Settings > Environment Variables**):
- `GEMINI_API_KEY=<your-key>` (for live Gemini summaries; omit for local summary fallback)
- `GEMINI_MODEL=gemini-3.5-flash-lite`

> **Persistence caveat:** Vercel serverless functions have a read-only filesystem except `/tmp`. On Vercel (`VERCEL=1`), SQLite defaults to `/tmp/khidmat.db` with `APP_ENV=staging`, `DEMO_MODE=1`, `SEED_DEMO_DATA=1`, and `SECURE_COOKIE=1` for preview demos. Data resets on cold starts. For durable production welfare records, deploy Option 2 (Docker/VPS with persistent `/data` volume) or connect PostgreSQL.

## Operational CLI Commands
```bash
# Initialize or migrate database only
python app.py migrate

# Create hot WAL-safe SQLite backup
python app.py backup backups/khidmat-backup.db
```

## Production Readiness Notes
- SQLite handles single-hub welfare operations cleanly (thousands of requests/day). For multi-region or high-write horizontal scaling across multiple containers, migrate `khidmat/db.py` to PostgreSQL.
- Schedule daily automated backups via cron/systemd timer calling `python app.py backup ...` and store encrypted off-host copies.
