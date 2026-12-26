> **December 27 release update** — Vercel production now runs on Neon PostgreSQL with private admin access and fixture accounts disabled. Earlier preview details below are historical. The delivery endpoint requires the recipient’s `handover_code`. See the [current walkthrough](demo/Khidmat-AI-Karachi.mp4) and [README](README.md).

# Final Release Handoff — Khidmat AI v6.0.4

Khidmat AI has been upgraded from the V5 single-file prototype into a modular, security-hardened, multi-portal welfare operations platform ready for local hackathon demonstration, GitHub publication, and containerized production deployment (once external credentials/hosting are supplied).

## Verified Completed Scope
- **Backend (`khidmat/`)**: Modular architecture (`config`, `validation`, `security`, `db`, `allocation`, `ai`, `service`, `api`, `wsgi`) with zero mandatory third-party runtime dependencies.
- **Database**: SQLite WAL schema v2 with foreign keys, CHECK constraints, indexes, versioned V5->V2 migration, hot online backup CLI (`python app.py backup`), and separated synthetic Karachi seed data (`SEED_DEMO_DATA=1`).
- **Four Role-Based Portals (`static/`)**: Complete enterprise humanitarian UI/UX (deep forest emerald, warm ivory, heritage gold), zero-CDN inline SVG icons/charts, strict CSP (zero `'unsafe-inline'`), English / Roman Urdu / Urdu (full RTL), responsive from `360×800` to `1920×1080`.
- **Automated & Browser Verification**: 30/30 unit, mocked Gemini AI, integration, and security/concurrency tests passing in both standard Python and `python -O`; Playwright Chromium E2E + 6-step interactive QA passing across all 4 portals, email signup, and 6 viewports with zero JS/console/CSP errors, zero failed HTTP calls, zero raw slugs/em-dashes, and zero horizontal overflow. See `TEST-RESULTS.txt` and `screenshots/`.
- **Packaging & Demo**: Clean local Git repository initialized (excluding secrets and DBs), complete 17-document Markdown suite, 14 actual Chromium screenshots, **recorded 38.2s H.264 demo video** (`demo/khidmat-ai-demo.mp4`), `DEMO.md` pitch/script/storyboard/Q&A, `SUBMISSION.md` Devpost package, and clean release archive at `D:\khidmat-ai\khidmat-ai-v6-release.zip`.

## Remaining External Items (Only External Credentials/Infrastructure)
1. **Live Google Gemini API verification**: DONE (`gemini-3.5-flash-lite`, verified locally and live on Vercel production `dpl_FKM89BQb9EBvVK1rASsVynbCegdz` with Roman Urdu + phone redaction, Urdu + CNIC redaction, and prompt-injection defense). *(Default changed from `gemini-2.5-flash`, which returned HTTP 404 on new Google AI Studio keys.)*
2. **Docker build execution**: Start Docker Desktop/Engine and run `docker compose up --build` (or push to GitHub Actions).
3. **GitHub remote publication**: DONE (`https://github.com/MustafaMoin/khidmat-ai`, branch `main`).
4. **Vercel deployment**: DONE — live at **`https://khidmat-ai-blue.vercel.app`** (project `mustafamoin67-9659/khidmat-ai`, deployment `dpl_FKM89BQb9EBvVK1rASsVynbCegdz`, `GEMINI_API_KEY` Secret + `GEMINI_MODEL=gemini-3.5-flash-lite` Config live-verified; note `/tmp/khidmat.db` is ephemeral for demo preview — use Docker/VPS for persistent real records). Connect GitHub Login Connection in Vercel Account Settings if you want automatic deploys on every push.
5. **Devpost upload**: Upload `demo/khidmat-ai-demo.mp4` (or record a narrated version using `DEMO.md`), fill repository/deployment/video URLs in `SUBMISSION.md`, and submit manually.
6. **Pre-pilot governance**: Complete independent security review and manual Urdu screen-reader (NVDA/VoiceOver) usability testing before onboarding real beneficiaries.

## Quick Startup
- **Windows (PowerShell):** `$env:DEMO_MODE="1"; python app.py`
- **macOS / Linux:** `DEMO_MODE=1 python3 app.py`
- **URL:** `http://127.0.0.1:8000`
- **Demo accounts (local only):** `admin`, `donor`, `beneficiary`, `volunteer` — password `Demo12345!`
