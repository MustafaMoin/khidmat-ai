# Changelog

## 6.0.4 — 2026-12-27 (Live Gemini 3.5 Flash Lite Verification)
### Changed
- Switched default `GEMINI_MODEL` from `gemini-2.5-flash` to `gemini-3.5-flash-lite` across `khidmat/config.py`, `.env.example`, `docker-compose.yml`, `tests/test_ai.py`, and docs after live API testing showed new Google AI Studio keys return HTTP 404 for `models/gemini-2.5-flash`.
- Added `GEMINI_API_KEY` (Secret) and `GEMINI_MODEL=gemini-3.5-flash-lite` (Config) to Vercel `production` environment (`mustafamoin67-9659/khidmat-ai`).
### Verified
- Live Gemini REST checks passed against `gemini-3.5-flash-lite` for Roman Urdu with phone redaction, Urdu script with CNIC redaction, and prompt-injection flagging without auto-approval.
- Redeployed Vercel production and verified `gemini_configured: true`, `gemini_model: "gemini-3.5-flash-lite"`, and live `/api/ai/analyze` returning `source: "gemini"`.

## 6.0.3 — 2026-12-27 (GitHub Published & Live on Vercel)
### Added
- Published repository to `https://github.com/MustafaMoin/khidmat-ai` (`main` branch).
- Deployed live to Vercel: **`https://khidmat-ai-blue.vercel.app`** (`mustafamoin67-9659/khidmat-ai`, deployment `dpl_24a6S6yK874eyZxQCXiC91coNuyp`, zero runtime errors in `vc logs`, strict CSP & HSTS verified).
- Added Vercel serverless WSGI adapter (`api/index.py` with path-restoration middleware for catch-all rewrites), `vercel.json`, `.vercelignore`, and comment-only `requirements.txt` (zero mandatory dependencies).
- Added `test_vercel_wsgi_entrypoint_serves_app_and_assets` verifying `/`, `/css/app.css`, `/api/meta`, strict CSP, rewrite restoration, and HTTPS `Secure` login cookies.

## 6.0.2 — 2026-12-27 (Humanized Copy, Simplified Signup & Live Browser QA)
### Added
- Zero-dependency `.env` loader (`load_dotenv_file()` in `khidmat/config.py`) so saving `GEMINI_API_KEY=...` in local `.env` works automatically without installing `python-dotenv` (explicit environment variables always take precedence; skipped when `APP_ENV=test`).
### Changed
- **Simplified authentication & signup**: accepts either an **email address** (e.g., `name@gmail.com`) or a simple username (3–32 chars, no spaces); `Your name` is now optional (defaults to email prefix or username); password policy simplified to **8+ characters with letters and at least one number** (common weak passwords still blocked).
- **Humanized UI & backend copy** across English, Roman Urdu, and Urdu: removed em-dashes, en-dashes, middle-dot clutter, inline arrows, raw snake_case slugs (`deterministic_fallback`, `exact_area`, `cross_town`), `[detected language: ...]` suffixes, and `[SYNTHETIC DEMO]` prefixes (replaced with clean **`Demo`** pill badges and preview banner).
- Re-recorded **`demo/khidmat-ai-demo.mp4`** (38.2s, 15 scenes) with clean humanized captions (zero em-dashes).
- Fixed logout/post-signup UX state reset (`state.authTab = "login"`, closing any open notification popover or mobile drawer) caught by the 6-step Playwright QA walkthrough.
- Aligned `API-DOCUMENTATION.md`, `SECURITY.md`, `PRIVACY.md`, `DEMO.md`, `SUBMISSION.md`, `RELEASE-CHECKLIST.md`, and `FINAL-HANDOFF.md`.

## 6.0.1 — 2026-12-27 (Polish, Accessibility, Audits & Demo Video)
### Added
- **Account & Security modal** in sidebar role card enabling profile inspection and password rotation (`POST /api/password`) with wrong-password rejection and other-session revocation.
- Recorded **actual H.264 walkthrough demo video** (`demo/khidmat-ai-demo.mp4`, 38.2s, 15 live Chromium scenes, Pillow emerald/gold caption bar, 0.96 MB).
- Programmatic WCAG 2.2 AA contrast, ARIA/label, and landmark audit (256/256 passing, 0 fails, `h1=1` per screen), asset/latency benchmark (41.9 KB gzip, 13–18 ms p50), isolated clean-venv smoke check, and `pip-audit -r requirements-prod.txt` (`No known vulnerabilities found`).

### Fixed
- Cleared hidden auth/app DOM containers on view transition so strictly one `<h1>` exists in the DOM at any time.
- Urdu RTL bidi polish: localized sidebar `ورک اسپیس`, handover prompt, decision explanation, AI summary label, and demo password note; wrapped dynamic English text in `<bdi>` and toasts in `dir="auto"` to prevent leading-period jumps.
- Mobile table `min-width: 520px` inside horizontal scroll containers to prevent mid-word squeezing at `360px`, and distinct green terminal node styling for `Delivered` requests.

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
