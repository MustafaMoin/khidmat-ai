# Khidmat AI

**Human-supervised food distribution and welfare operations platform for Karachi, Pakistan.**

- **[Open Khidmat AI](https://khidmat-ai-blue.vercel.app)** · Vercel and Neon PostgreSQL · Create a donor, household or volunteer account. Staff access is private.
- **[Watch the one-minute walkthrough](demo/Khidmat-AI-Karachi.mp4)** · See one request go from Roman Urdu to a verified handover.
- **GitHub Repository:** https://github.com/MustafaMoin/khidmat-ai

Designed for the **Khidmat — Food and Welfare** challenge track of CodeStorm Karachi. Built to demonstrate practical operational workflows suitable for organizations such as Saylani Welfare International Trust (*independent community prototype; no official partnership or endorsement is claimed*).

---

## One delivery in Korangi

A kitchen offers 12 meals. A household requests four in Roman Urdu. With consent, Gemini suggests a summary. A coordinator checks the match, records a reason and assigns a volunteer. At handover the household shares its code. The server checks it before confirming four delivered and eight available. These figures come from a controlled test with fictional accounts.

| Staff match review | Household tracking in Urdu |
|---|---|
| ![Dispatch](screenshots/story-05-allocation.png) | ![Urdu tracking](screenshots/story-07-urdu.png) |

**Built by Mustafa Moin** · Solo design, implementation, testing and deployment for CodeStorm Karachi.

## Key Capabilities

- **Four Role-Based Portals**
  - **Admin Operations Overview**: KPI dashboard, request review queue (Approve / Reject / Needs Info with recorded reasons), duplicate review, rule-based allocation approval, food-safety inventory monitoring, exception resolution (reassign or cancel with safe restock), volunteer roster, live analytics, filterable audit logs, CSV export, and user account provisioning.
  - **Donor Portal**: Donation submission with category, unit, pickup window, preparation & expiry timestamps, automatic expiry blocking, stock utilization tracking, anonymized delivery confirmations, and personal impact metrics.
  - **Beneficiary Portal**: Simple, dignified request submission in **English**, **Roman Urdu**, and **Urdu (full RTL)**, household size & urgency selection, explicit AI consent toggle, request tracking stepper (`Pending -> Approved -> Assigned -> Pickup Confirmed -> In Transit -> Delivered`), transparent administrative explanations, handover codes, and edit/withdraw controls.
  - **Volunteer Portal**: Field-ready pickup and delivery cards with enforced state transitions (`Assigned -> Pickup Confirmed -> In Transit -> Delivered`), handover codes, handling instructions, operational issue reporting, and delivery history.
- **Transparent, Explainable Allocation Engine**: Deterministic 0–100 scoring using urgency (30), wait time (20), household need (10), category compatibility (15), Karachi town adjacency (15), and FEFO expiry urgency (10). Zero protected attributes used. Supports partial fulfillment and prevents negative stock or double allocation atomically.
- **Privacy-First Google Gemini Integration**: Uses Google Gemini REST `generateContent` with `x-goog-api-key` header, `systemInstruction`, strict JSON `responseSchema`, timeout & bounded retries, prompt-injection neutralization, mandatory consent, Pakistani PII redaction (CNIC, phone, email, address, self-introduction name), and a deterministic multilingual EN/Urdu/Roman-Urdu fallback when no API key is set.
- **Zero Mandatory Third-Party Runtime Dependencies**: Runs locally on Python 3.10+ standard library and SQLite (WAL mode, foreign keys, versioned migrations). Includes a PEP 3333 WSGI adapter (`khidmat.wsgi:application`) and hardened `Dockerfile` using `gunicorn` for Linux/container deployments.

---

## Screenshots

| Sign-In & Mission | Admin Operations Overview |
|---|---|
| ![Sign-In Desktop](screenshots/01-login-desktop.png) | ![Admin Overview](screenshots/03-admin-overview-desktop.png) |

| Explainable Allocation Review | Beneficiary Portal (Urdu RTL) |
|---|---|
| ![Allocation Review](screenshots/04-admin-allocation-desktop.png) | ![Beneficiary Urdu RTL](screenshots/09-beneficiary-urdu-rtl.png) |

| Volunteer Active Tasks | Mobile Responsive (390×844) |
|---|---|
| ![Volunteer Tasks](screenshots/11-volunteer-tasks-desktop.png) | ![Admin Mobile](screenshots/13-admin-mobile-390.png) |

*(All screenshots are actual Chromium captures of the running application using clearly labeled synthetic Karachi demonstration data.)*

---

## Production

The Vercel entry point requires a private `ADMIN_PASSWORD` and Neon `DATABASE_URL`. Install `requirements.txt` for PostgreSQL. The WSGI service initializes its schema and serializes inventory changes with a transaction-scoped advisory lock. The public site never enables fixture accounts. Production uses a fresh database with no imported preview records. For a local SQLite installation without fixtures, set `ADMIN_PASSWORD` and a new `KHIDMAT_DB` path and start `python app.py`.

## Quick Start for isolated local tests

### Windows (PowerShell)
```powershell
$env:DEMO_MODE="1"
python app.py
```

### macOS / Linux (Bash)
```bash
DEMO_MODE=1 python3 app.py
```

Open **http://127.0.0.1:8000**.

### Optional: Live Google Gemini API
```bash
export GEMINI_API_KEY="your-key-here"
export GEMINI_MODEL="gemini-3.5-flash-lite"
DEMO_MODE=1 python3 app.py
```
If `GEMINI_API_KEY` is omitted, the application remains fully functional using the local EN/Urdu/Roman-Urdu summary fallback and labels outputs **`Local summary`**.

---

## Demo Accounts (Local Synthetic Mode Only)

When `DEMO_MODE=1` is set (strictly refused when `APP_ENV=production`), four synthetic accounts are created with password **`Demo12345!`**:

| Username | Role | Persona |
|---|---|---|
| `admin` | Operations Admin | Operations Lead (Demo) |
| `donor` | Donor | Al-Khair Kitchen (Demo) |
| `beneficiary` | Beneficiary | Household Member (Demo) |
| `volunteer` | Volunteer | Bilal Q. (Rider) |

> **Security notice:** Never enable `DEMO_MODE=1` on a public server. Use `APP_ENV=production`, `SECURE_COOKIE=1`, `ADMIN_PASSWORD=...`, and HTTPS behind a reverse proxy.

---

## Testing & Verification

```bash
# Run full unit, AI (mocked Gemini), integration, and security suite
python test_flow.py

# Run under Python optimization (-O)
python -O test_flow.py

# Run Chromium E2E, 6-viewport responsive check, Urdu RTL, and screenshot capture
python test_browser.py
```

See [TESTING.md](TESTING.md) for verified results and test scope.

---

## Architecture & Project Structure

```text
khidmat-ai/
├── app.py                  # Entrypoint (server, migrate CLI, online backup CLI)
├── khidmat/                # Modular Python backend (config, db, security, validation, allocation, ai, service, api, wsgi)
├── static/                 # CSP-safe frontend (index.html, css/app.css, js/*.js, assets/)
├── tests/                  # Automated unit, AI, integration, and security tests
├── test_flow.py            # Unified unittest runner
├── test_browser.py         # Chromium E2E + 6-viewport audit + screenshot capture
├── screenshots/            # Actual application screenshots
├── Dockerfile              # Hardened non-root production image (gunicorn + healthcheck)
├── docker-compose.yml      # Persistent volume + read-only filesystem compose config
├── .github/workflows/      # GitHub Actions CI workflow
└── *.md                    # Complete engineering, security, privacy, demo & submission docs
```

---

## Documentation Index

- [ARCHITECTURE.md](ARCHITECTURE.md) — System design, data flow, and technical decisions
- [PRODUCT-REQUIREMENTS.md](PRODUCT-REQUIREMENTS.md) — Functional & non-functional scope
- [API-DOCUMENTATION.md](API-DOCUMENTATION.md) — REST endpoints, payloads, and status codes
- [DATABASE.md](DATABASE.md) — Schema, indexes, migrations, backup & recovery
- [SECURITY.md](SECURITY.md) — Security controls, OWASP mapping, and reporting
- [PRIVACY.md](PRIVACY.md) — Data minimization, role shielding, and AI PII redaction
- [AI-INTEGRATION.md](AI-INTEGRATION.md) — Gemini REST integration, schemas, and fallback
- [ALLOCATION-ENGINE.md](ALLOCATION-ENGINE.md) — Scoring math, fairness, and limitations
- [TESTING.md](TESTING.md) — Test matrix, commands, and limitations
- [DEPLOYMENT.md](DEPLOYMENT.md) — Docker, WSGI, HTTPS, backups, and env configuration
- [DEMO.md](DEMO.md) — Elevator pitch, 2–3 min script, storyboard, judge Q&A + recorded **`demo/khidmat-ai-demo.mp4`** walkthrough (38.2s, 1280×720 H.264)
- [SUBMISSION.md](SUBMISSION.md) — Factual Devpost submission package
- [RELEASE-CHECKLIST.md](RELEASE-CHECKLIST.md) — Verified release gates
- [FINAL-HANDOFF.md](FINAL-HANDOFF.md) — Handoff notes and external blockers
- [CHANGELOG.md](CHANGELOG.md) — Version history

---

## Known Limitations

- Live Google Gemini API is verified using **`gemini-3.5-flash-lite`** (with automatic local fallback when `GEMINI_API_KEY` is unset or rate-limited).
- Docker Engine daemon was unavailable in this build environment, so `Dockerfile` and `docker-compose.yml` were verified structurally rather than executed via `docker build`.
- SMS/WhatsApp notifications, GPS routing, identity verification documents, and cold-chain temperature sensors are out of scope for this release.
- No independent third-party penetration test or formal security certification has been performed.

---

## License

MIT License — see [LICENSE](LICENSE).
