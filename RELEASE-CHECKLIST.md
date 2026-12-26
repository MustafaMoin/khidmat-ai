> **December 27 release update** — Vercel production now runs on Neon PostgreSQL with private admin access and fixture accounts disabled. Earlier preview details below are historical. The delivery endpoint requires the recipient’s `handover_code`. See the [current walkthrough](demo/Khidmat-AI-Karachi.mp4) and [README](README.md).

# Release Checklist — Khidmat AI v6.0.4

Status Legend:
- `COMPLETE AND VERIFIED` — implemented and verified with actual test/browser evidence in this session
- `IMPLEMENTED BUT NOT LIVE-VERIFIED` — built and verified structurally/with mocks; requires external runtime/key to test live
- `BLOCKED BY EXTERNAL REQUIREMENT` — requires external account, repo destination, hosting, or user action

## Functionality Gate
- [x] `COMPLETE AND VERIFIED` — Admin Operations Portal (KPIs, review queue, allocation review, food safety, exceptions, volunteers, analytics, audit CSV, users)
- [x] `COMPLETE AND VERIFIED` — Donor Portal (donation creation, food safety checks, stock tracking, withdraw, anonymized delivery updates)
- [x] `COMPLETE AND VERIFIED` — Beneficiary Portal (EN / Roman Urdu / Urdu RTL, AI consent + triage, status stepper, decision reasons, handover code, edit/withdraw)
- [x] `COMPLETE AND VERIFIED` — Volunteer Portal (strict `Assigned -> Pickup Confirmed -> In Transit -> Delivered` state machine, handover code, issue reporting, history)
- [x] `COMPLETE AND VERIFIED` — Deterministic allocation engine (6-factor 0–100 score, FEFO expiry, Karachi zone proximity, partial fulfillment, fuzzy duplicate detection, fairness invariant)
- [x] `COMPLETE AND VERIFIED` — Persistent SQLite WAL DB, foreign keys, CHECK constraints, indexes, V5->V2 migration, hot online backup API

## Design & Accessibility Gate
- [x] `COMPLETE AND VERIFIED` — Bespoke design system (deep forest emerald, warm ivory, heritage gold, editorial serif headings, zero-CDN SVG icons & charts)
- [x] `COMPLETE AND VERIFIED` — Full Urdu RTL layout mirroring and `dir="auto"` mixed-script isolation
- [x] `COMPLETE AND VERIFIED` — Actual Chromium visual verification across 6 viewports (`1920×1080`, `1440×900`, `1024×768`, `768×1024`, `390×844`, `360×800`), 0 horizontal overflow, 0 CSP/console errors
- [x] `COMPLETE AND VERIFIED` — Programmatic WCAG 2.2 AA contrast (256/256 pass, 0 fails), ARIA labels (0 missing), button names (0 missing), `h1=1` per screen, keyboard `Tab` skip-link & `Escape` modal dismissal
- [ ] `IMPLEMENTED BUT NOT LIVE-VERIFIED` — Manual screen-reader pass (NVDA/VoiceOver) with Urdu users

## AI Gate
- [x] `COMPLETE AND VERIFIED` — Server-side Gemini REST integration (`x-goog-api-key`, `systemInstruction`, strict `responseSchema`, timeout, retries, prompt-injection defense, PII redaction, consent gate) tested with HTTP mocks
- [x] `COMPLETE AND VERIFIED` — Deterministic EN / Roman Urdu / Urdu fallback tested live in backend tests and Chromium E2E
- [x] `COMPLETE AND VERIFIED` — Live Google Gemini API call (`gemini-3.5-flash-lite`, verified both locally and on live Vercel production `dpl_FKM89BQb9EBvVK1rASsVynbCegdz` with Roman Urdu + phone redaction, Urdu script + CNIC redaction, and prompt-injection defense; `gemini-2.5-flash` returned HTTP 404 on new keys and was replaced as default)

## Security Gate
- [x] `COMPLETE AND VERIFIED` — Email-or-username signup, optional display name, and 8+ char letter+number password rule (PBKDF2-HMAC-SHA256 600k iterations + legacy V5 rehash), lockout, IP rate limiting
- [x] `COMPLETE AND VERIFIED` — SHA-256 hashed server-side sessions, `HttpOnly; SameSite=Strict` cookies, CSRF synchronizer token, Origin check, cookie clear on logout
- [x] `COMPLETE AND VERIFIED` — RBAC, IDOR prevention, cross-role privacy shielding, parameterized SQL, strict CSP (zero `'unsafe-inline'`), path traversal guard, CSV formula neutralization, concurrent race-test safety, `APP_ENV=production DEMO_MODE=1` refusal
- [x] `COMPLETE AND VERIFIED` — Static secret scan (0 hardcoded API keys / private keys) and `pip-audit -r requirements-prod.txt` (no known vulnerabilities found)
- [ ] `BLOCKED BY EXTERNAL REQUIREMENT` — Independent third-party penetration test / formal security certification (not performed)

## Testing Gate
- [x] `COMPLETE AND VERIFIED` — Python compilation (`compileall`) & JS syntax checks (`node --check`)
- [x] `COMPLETE AND VERIFIED` — 30/30 unit, AI-mock, integration, and security tests pass in standard Python and `-O` mode
- [x] `COMPLETE AND VERIFIED` — Full 6-step interactive Playwright Chromium QA (auth EN/Urdu RTL, email signup `mustafa.qa@example.com`, Admin tabs & profile modal, Beneficiary PII redaction & Local summary, Volunteer strict lifecycle, Donor zero-PII check, 0 raw tokens/em-dashes)

## DevOps, GitHub & Documentation Gate
- [x] `COMPLETE AND VERIFIED` — Modular package, `.env.example`, `.gitignore`, `.dockerignore`, `requirements-prod.txt`, `LICENSE`, expanded GitHub Actions CI, WSGI adapter (`WSGI_IMPORT: PASS`)
- [ ] `IMPLEMENTED BUT NOT LIVE-VERIFIED` — `Dockerfile` & `docker-compose.yml` image build (Docker daemon not running in this environment)
- [x] `COMPLETE AND VERIFIED` — Full documentation suite (17 Markdown docs + 14 actual Chromium screenshots + `DEMO.md` + `SUBMISSION.md`)
- [x] `COMPLETE AND VERIFIED` — Local Git repository initialized with clean commit and verified release ZIP archive
- [x] `COMPLETE AND VERIFIED` — Published to GitHub repository (`https://github.com/MustafaMoin/khidmat-ai`, `main` branch pushed)
- [x] `COMPLETE AND VERIFIED` — Live Vercel production deployment (`https://khidmat-ai-blue.vercel.app`, deployment `dpl_FKM89BQb9EBvVK1rASsVynbCegdz`, HTTP 200 on `/api/health`, `/api/ready`, `/api/meta` with `gemini_configured: true` & `gemini_model: "gemini-3.5-flash-lite"`, live `/api/ai/analyze` returning `source: "gemini"`, `POST /api/login` with `Secure; HttpOnly; SameSite=Strict` cookie, 0 runtime errors in `vercel logs`, strict CSP & HSTS)
- [x] `COMPLETE AND VERIFIED` — Clean isolated Python venv verification (zero third-party runtime packages; `/api/health`, `/api/ready`, schema v2), asset budget (41.9 KB gzip), and local latency benchmark (13–18 ms p50)
- [x] `COMPLETE AND VERIFIED` — Actual captioned H.264 demo video recorded from live Chromium app (`demo/khidmat-ai-demo.mp4`, 38.2s, humanized UI & captions)
- [ ] `BLOCKED BY EXTERNAL REQUIREMENT` — Upload demo video to external host (YouTube/Vimeo) and paste URL in `SUBMISSION.md`
