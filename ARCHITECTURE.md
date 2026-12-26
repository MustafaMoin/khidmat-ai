> **December 27 release update** — Vercel production now runs on Neon PostgreSQL with private admin access and fixture accounts disabled. Earlier preview details below are historical. The delivery endpoint requires the recipient’s `handover_code`. See the [current walkthrough](demo/Khidmat-AI-Karachi.mp4) and [README](README.md).

# Architecture Overview

Khidmat AI follows a clean, layered architecture with strict separation between HTTP transport, domain business logic, persistence, deterministic allocation, and AI integration.

## High-Level Component Diagram

```mermaid
flowchart TB
    Browser["Web Browser (Desktop / Tablet / Mobile, EN / Roman Urdu / Urdu RTL)"]
    Static["Static Assets (/static: HTML, CSS, JS, SVG)"]
    Transport["HTTP / WSGI Transport (khidmat/api.py, khidmat/wsgi.py)"]
    Security["Security Guards (CSP, Origin, CSRF Token, Rate Limit, Session Hash)"]
    Service["Domain Service Layer (khidmat/service.py)"]
    Validation["Strict Validation & Food Safety (khidmat/validation.py)"]
    Alloc["Deterministic Allocation Engine (khidmat/allocation.py)"]
    AI["AI Triage & PII Redactor (khidmat/ai.py)"]
    DB[("SQLite WAL Database (khidmat/db.py)")]
    Gemini["Google Gemini REST API (Optional, Server-Side Only)"]

    Browser --> Static
    Browser --> Transport
    Transport --> Security
    Security --> Service
    Service --> Validation
    Service --> Alloc
    Service --> AI
    Service --> DB
    AI -.->|"Redacted text + consent"| Gemini
    AI -->|"Fallback when unconfigured/unavailable"| Alloc
```

## End-to-End Welfare Coordination Workflow

```mermaid
sequenceDiagram
    participant B as Beneficiary
    participant D as Donor
    participant AI as AI / Fallback
    participant E as Allocation Engine
    participant A as Admin (Human)
    participant V as Volunteer

    B->>AI: Optional consented text (PII redacted)
    AI-->>B: Structured summary & flags (never denies)
    B->>A: Submit request (Pending)
    D->>A: Offer donation (prep/expiry validated)
    A->>A: Review request (Approve / Needs Info / Reject + reason)
    E-->>A: Ranked explainable matches (FEFO, area, urgency, wait)
    A->>V: Approve allocation & dispatch (Assigned + handover code)
    V->>V: Pickup Confirmed -> In Transit -> Delivered
    V-->>A: Report exception if needed (Failed -> Reassign/Cancel)
```

## Module Responsibilities

| Module | Purpose |
|---|---|
| `app.py` | CLI entrypoint (`serve`, `migrate`, `backup`), JSON structured logging, graceful shutdown. |
| `khidmat/config.py` | Environment configuration, safety gates (`DEMO_MODE` refused in production), Karachi town adjacency, category/unit enums, allocation weights. |
| `khidmat/validation.py` | Control-char stripping, strict integer/enum/text validation (`-O` safe), food-safety expiry window checks, CSV formula neutralization. |
| `khidmat/security.py` | PBKDF2-HMAC-SHA256 (600,000 iterations + legacy V5 rehash), password policy, sliding-window rate limiter, Pakistani PII redaction, strict CSP & security headers. |
| `khidmat/db.py` | SQLite WAL factory, `BEGIN IMMEDIATE` transaction manager, foreign keys, CHECK constraints, indexes, versioned V5->V2 migration, synthetic demo seeder, online backup API. |
| `khidmat/allocation.py` | Pure deterministic scoring (0–100), FEFO expiry weighting, adjacent Karachi zone scoring, partial-fulfillment planning, Jaccard fuzzy duplicate detection. |
| `khidmat/ai.py` | Google Gemini REST client (`x-goog-api-key`, `systemInstruction`, `responseSchema`, backoff retries), prompt-injection defense, EN/Urdu/Roman-Urdu deterministic fallback. |
| `khidmat/service.py` | Complete RBAC, object-level authorization, atomic inventory updates, delivery state machine, exception resolution, notifications, real analytics, audit CSV export. |
| `khidmat/api.py` | Transport-agnostic `ApiRouter`, path-traversal-safe static serving, CSRF/Origin verification, consistent JSON error envelope, `/api/health`, `/api/ready`. |
| `khidmat/wsgi.py` | PEP 3333 WSGI `application` adapter for Gunicorn/Waitress production servers. |

## Key Technical Decisions

1. **Zero mandatory third-party runtime dependencies**: Anyone can run `python app.py` and `python test_flow.py` directly on Python 3.10+ without package friction; production Linux containers run `gunicorn` via `requirements-prod.txt`.
2. **SQLite WAL + `BEGIN IMMEDIATE`**: Eliminates concurrent stock race conditions (verified via multi-threaded allocation race test) and supports multi-worker reads cleanly while staying simple to back up and deploy for single-node welfare hubs.
3. **Strict CSP with zero `'unsafe-inline'`**: External CSS/JS modules, no inline event handlers, and CSSOM-driven progress widths (`data-pct`) prevent XSS execution vectors and pass Chromium with zero CSP console errors.
4. **Hashed session tokens in SQLite**: Sessions survive server restarts, work across WSGI workers, and cannot be replayed directly from a leaked database snapshot.
5. **No CDN dependencies**: System editorial typography and custom inline SVG icons/charts keep the app fast, private, and fully functional in offline or low-connectivity environments.
