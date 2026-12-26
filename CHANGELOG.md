# Changelog

## 6.0.0 — 2026-12-27 (Production-Ready Release Upgrade)
### Added
- Modular Python backend package (`khidmat/`): `config`, `validation`, `security`, `db`, `allocation`, `ai`, `service`, `api`, `wsgi`.
- SQLite Schema v2 with WAL mode, foreign keys, CHECK constraints, indexes, versioned V5->V2 automatic migration, hot online backup CLI (`python app.py backup`), and clearly labeled synthetic Karachi seed dataset (`SEED_DEMO_DATA=1`).
- Full four-portal frontend redesign (`static/`): deep forest emerald + warm ivory + heritage gold design system, collapsible sidebar, mobile drawer, notifications popover, modals, toasts, search/filter/pagination, zero-CDN SVG charts and score rings, **English / Roman Urdu / Urdu (full RTL)** localization.
- Multi-category inventory, food-safety preparation/expiry validation, automatic expiry blocking, partial fulfillment, atomic concurrency-safe allocation with idempotency keys, request review workflow (`Approved`, `Rejected`, `Needs Info`) with recorded reasons, volunteer exception reporting & admin resolve/reassign/safe-restock.
- Google Gemini REST integration (`x-goog-api-key`, `systemInstruction`, strict `responseSchema`, backoff retries, prompt-injection defense, Pakistani PII redaction) + deterministic EN/Urdu/Roman-Urdu fallback.
- Security hardening: PBKDF2-SHA256 600k iterations (+ automatic legacy V5 rehash), password policy, SHA-256 hashed persisted sessions, CSRF synchronizer tokens, per-account lockout, strict CSP without `'unsafe-inline'`, CSV formula neutralization, production guard refusing `DEMO_MODE=1`.
- 28 automated unit, AI-mock, integration, and security/concurrency tests (`test_flow.py`), plus comprehensive Chromium E2E across 4 portals & 6 viewports (`test_browser.py`) with 14 actual screenshots.
- Complete documentation suite, `LICENSE`, `.env.example`, `.dockerignore`, hardened `Dockerfile` (Gunicorn), `docker-compose.yml`, and expanded GitHub Actions CI.

### Removed
- Obsolete single-file minified `index.html` at repository root (replaced by modular `static/`).

## 5.0.0 (Baseline Audited)
- Single-file `app.py` + minified `index.html` local prototype with in-memory sessions, exact-string duplicate check, basic rules matching, and single HTTP integration test.
