# Testing & Verification Guide

## Running the Test Suite

```bash
# Unit, AI (mocked Gemini), integration, and security tests
python test_flow.py

# Same suite under Python optimization (-O; validates no assertions used for logic)
python -O test_flow.py

# Full Chromium E2E, 6-viewport responsive check, Urdu RTL, and screenshots
python test_browser.py

# Syntax checks
python -m compileall -q app.py test_flow.py test_browser.py khidmat tests
node --check static/js/app.js
```

## Coverage Matrix

| Suite | File | Scope |
|---|---|---|
| Unit | `tests/test_unit.py` | Integer/text/username validation, food-safety expiry windows, CSV formula neutralization, PBKDF2 hashing & V5 legacy rehash, password policy, Pakistani PII redaction, allocation scoring, FEFO priority, partial fulfillment, fairness invariant, fuzzy duplicate detection, delivery state machine. |
| AI Integration | `tests/test_ai.py` | Mocked Gemini REST (`x-goog-api-key` header, PII redaction before egress, schema validation), prompt-injection closing-tag escape & eligibility claim sanitization, malformed JSON / HTTP 429 retry / timeout fallback, EN/Urdu/Roman-Urdu deterministic fallback. |
| End-to-End Integration | `tests/test_integration.py` | Full 13-step live HTTP lifecycle across all 4 roles, consent gate, partial allocation, idempotency replay block, strict delivery transitions (`Assigned -> Pickup Confirmed -> In Transit -> Delivered`), failure reporting + cancel & safe restock, anonymized donor impact, CSV audit export, SQLite online backup, legacy V5 DB migration, registration blocking `admin`. |
| Security | `tests/test_security.py` | `APP_ENV=production DEMO_MODE=1` refusal, strict CSP without `'unsafe-inline'`, security headers, CSRF & Origin rejection, logout cookie expiry & session revocation, account lockout, RBAC cross-role isolation, IDOR edit block, SQL injection parameterization, path traversal guard, `Transfer-Encoding` rejection, payload cap (`413`), malformed cookies, expired donation block, multi-threaded concurrent allocation race test. |
| Browser E2E | `test_browser.py` | Real Chromium across all 4 portals, Urdu RTL switch, AI assist preview, allocation approval, volunteer delivery step updates, Escape modal close, 6 viewports (`1920×1080`, `1440×900`, `1024×768`, `768×1024`, `390×844`, `360×800`), zero JS/console/CSP errors, zero failed HTTP calls, zero horizontal overflow, screenshot capture. |

## Verified Benchmarks & Audits (2026-12-27)

- **Clean Isolated Virtual Environment:** `python -m venv` (zero pip installs) → `app.py migrate` → `/api/health` (`ok: true`), `/api/ready` (`status: ready`, `schema_version: 2`).
- **Dependency Audit (`pip-audit -r requirements-prod.txt`):** `No known vulnerabilities found`.
- **Static Secret Scan:** `0` matches for hardcoded API keys or private key headers.
- **Frontend Payload Size:** **174,545 B raw** (**41,913 B gzip**) across all 10 static files (`app.js` 19.7 KB gz, `app.css` 7.2 KB gz, `i18n.js` 6.8 KB gz).
- **Local API Latency (25 req/endpoint, `ThreadingHTTPServer`):**
  - `/` p50 `13.04 ms` · `/api/health` p50 `14.72 ms` · `/api/ready` p50 `15.42 ms`
  - `/api/meta` p50 `15.43 ms` · `/api/data` p50 `16.98 ms` · `/api/matches` p50 `16.47 ms` · `/api/analytics` p50 `17.91 ms`
- **WCAG 2.2 AA Contrast & Semantics (Chromium):**
  - `login_en`: 29/29 pass, `h1=1`, `0` label/button issues
  - `admin_overview`: 68/68 pass, `h1=1`, `0` label/button issues
  - `admin_allocations`: 91/91 pass, `h1=1`, `0` label/button issues
  - `beneficiary_new_en`: 34/34 pass, `h1=1`, `0` label/button issues
  - `beneficiary_new_ur_rtl`: 34/34 pass, `h1=1`, `dir=rtl`, `0` label/button issues
  - First `Tab` focus lands on skip link (`a.skip-link`); Account & Security modal rejects wrong current password and closes via `Escape`.

## Test Limitations
- Live Google Gemini API calls require an external API key (tested via HTTP mocks and deterministic fallback).
- Docker image build/run was not executed in this environment because the Docker daemon was stopped.
- Manual screen-reader pass (NVDA/VoiceOver) and external load/penetration testing remain recommended before wide public rollout.
