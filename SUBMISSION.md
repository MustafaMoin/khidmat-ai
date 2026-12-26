> **December 27 release update** — Vercel production now runs on Neon PostgreSQL with private admin access and fixture accounts disabled. Earlier preview details below are historical. The delivery endpoint requires the recipient’s `handover_code`. See the [current walkthrough](demo/Khidmat-AI-Karachi.mp4) and [README](README.md).

# Devpost Submission Package — Khidmat AI

- **Project Name:** Khidmat AI
- **Tagline:** Human-supervised welfare operations platform connecting Karachi households, donors, volunteers, and operators with explainable allocation and privacy-first multilingual AI.
- **Challenge Track:** Khidmat — Food and Welfare (CodeStorm Karachi)

## Inspiration
In Karachi, community kitchens, donors, and welfare networks distribute thousands of meals and ration packs daily, yet fragmented spreadsheets and messaging threads make coordination fragile — causing expired cooked meals, duplicated requests, delayed dispatch to urgent families, and limited auditability. We built **Khidmat AI** to explore a calm, dignified, human-centered operational platform tailored to these workflows (*independent prototype; not officially endorsed by or affiliated with Saylani Welfare International Trust*).

## What It Does
Khidmat AI provides four role-based portals on one cohesive platform:
- **Admin Operations Command Center:** Request review queue with recorded reasons, duplicate alerts, explainable 0–100 allocation review, food-safety inventory monitoring, exception resolution (reassign or cancel with safe restock), real DB-derived analytics, audit CSV export, and user management.
- **Donor Portal:** Offer multi-category donations with preparation/expiry metadata, automatic expired-stock blocking, stock progress bars, and anonymized delivery confirmations.
- **Beneficiary Portal:** Simple, dignified request submission in **English**, **Roman Urdu**, and **Urdu (full RTL)** with explicit AI consent, transparent status stepper, decision explanations, handover codes, and edit/withdraw controls.
- **Volunteer Portal:** Field-ready pickup and delivery cards enforcing `Assigned -> Pickup Confirmed -> In Transit -> Delivered` plus operational issue reporting.

## How It Works & How We Built It
- **Backend:** Modular Python 3.10+ standard library (`khidmat/`) with zero mandatory runtime dependencies, plus a PEP 3333 WSGI adapter (`gunicorn`) for containerized Linux deployment.
- **Database:** SQLite in WAL mode with foreign keys, CHECK constraints, indexes, `BEGIN IMMEDIATE` atomic stock transactions, versioned V5->V2 migration, and hot online backups.
- **Allocation Engine:** Deterministic, auditable 6-factor scoring (urgency, wait time, household need, category match, Karachi town adjacency, and FEFO expiry). Zero protected attributes are used. Supports partial fulfillment and prevents negative stock or race-condition double allocation.
- **AI Integration:** Optional Google Gemini REST (`gemini-3.5-flash-lite`) with `x-goog-api-key` header, `systemInstruction`, strict JSON `responseSchema`, timeout/retry handling, prompt-injection neutralization, mandatory consent, Pakistani PII redaction (CNIC, phone, email, address, name phrases), and an EN/Urdu/Roman-Urdu deterministic fallback.
- **Frontend:** Custom editorial humanitarian design system (deep forest emerald, warm ivory, heritage gold), zero-CDN inline SVG icons and charts, strict CSP without `'unsafe-inline'`, full Urdu RTL support, responsive from `360×800` to `1920×1080`.
- **Security & Testing:** PBKDF2-SHA256 (600,000 iterations), hashed server-side sessions, CSRF tokens, rate limiting & account lockout, RBAC/IDOR checks, CSV formula neutralization, 28 automated tests (unit, mocked Gemini, integration, security/concurrency) passing in standard and `-O` mode, plus Chromium E2E across all 4 portals and 6 viewports with zero JS/CSP errors.

## Challenges We Encountered
- Enforcing strict `Content-Security-Policy` (`script-src 'self'; style-src 'self'`) without `'unsafe-inline'` required refactoring all dynamic bar widths to CSSOM hydration and avoiding inline SVG/event handlers.
- Making SQLite safe under concurrent multi-threaded allocation requests required switching to explicit `isolation_level=None` with `BEGIN IMMEDIATE` and conditional atomic stock decrements.
- Ensuring clean Urdu RTL layout alongside mixed English/Roman-Urdu request text required `dir="auto"` isolation on content blocks and mirrored navigation indicators.
- Visually inspecting actual Chromium screenshots caught oversized unstyled SVG icons and a subtle mobile table grid overflow (`min-width: 0`) that unit tests alone could never have detected.

## Accomplishments & What We Learned
- Delivered a complete, working, zero-dependency, security-hardened 4-portal operations platform backed by automated tests and real Chromium visual verification across 6 viewports.
- Learned how powerful honest UX transparency is for humanitarian AI: clearly distinguishing `Live Gemini` vs `Deterministic Fallback`, showing exact PII types redacted, and never letting AI autonomously deny help.

## Future Roadmap
- Live Gemini API evaluation using consented synthetic Karachi transcripts.
- SMS/WhatsApp handover notifications and offline-first PWA sync for low-bandwidth volunteers.
- Optional PostgreSQL adapter for multi-hub horizontal scaling.
- Independent third-party security assessment and Urdu screen-reader usability testing with welfare practitioners.

## Technology Stack
Python 3.12 · SQLite (WAL) · HTML5 · CSS3 · Vanilla JavaScript · SVG Data Visualizations · Google Gemini REST API (`gemini-3.5-flash-lite`) · Gunicorn · Docker · GitHub Actions · Playwright

## Links & Media *(Update manually before submitting)*
- **GitHub Repository URL:** https://github.com/MustafaMoin/khidmat-ai
- **Live Deployment URL:** https://khidmat-ai-blue.vercel.app *(preview deployment backed by ephemeral `/tmp/khidmat.db` SQLite with `DEMO_MODE=1`; verified live HTTP 200 & Chromium login/admin flow)*
- **Demo Video File:** Included locally at `demo/khidmat-ai-demo.mp4` (38.2s captioned H.264 walkthrough recorded from the live app, 0.88 MB — ready to upload to YouTube/Vimeo/Devpost; add hosted video URL before submitting)
- **Actual Screenshots:** Included in `screenshots/` (`01-login-desktop.png` through `14-beneficiary-mobile-360.png`).

## Verified Engineering & Quality Highlights
- **Accessibility:** Programmatic Chromium WCAG 2.2 AA check passed **256/256** visible text contrast checks (`0` failures), `0` missing form labels, `0` unnamed buttons, strict `h1=1` per screen, keyboard `Tab` → skip link and `Escape` modal dismissal, and full Urdu RTL mirroring.
- **Performance & Footprint:** **174.5 KB raw / 41.9 KB gzip** total frontend payload across zero-CDN assets; local API median latency **13–18 ms** (`/` p50 `13.0 ms`, `/api/data` p50 `17.0 ms`, `/api/matches` p50 `16.5 ms`).
- **Clean Install & Supply Chain:** Verified inside a fresh isolated Python venv with zero third-party packages; `pip-audit -r requirements-prod.txt` reported **no known vulnerabilities found**.

*(All shown metrics and screenshots use synthetic demonstration data. No real-world field adoption, partnerships, or beneficiary counts are claimed.)*
