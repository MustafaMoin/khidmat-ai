> **December 27 release update** — Vercel production now runs on Neon PostgreSQL with private admin access and fixture accounts disabled. Earlier preview details below are historical. The delivery endpoint requires the recipient’s `handover_code`. See the [current walkthrough](demo/Khidmat-AI-Karachi.mp4) and [README](README.md).

# API Documentation

All state-changing API requests (`POST`, `PATCH`, `PUT`, `DELETE`) require `Content-Type: application/json`, pass `Origin` validation, and (once authenticated) carry the session's `X-CSRF-Token` header returned from `/api/login`, `/api/register`, `/api/me`, and `/api/data`.

Error responses follow a consistent JSON envelope:
```json
{ "ok": false, "error": "Human-readable message", "code": "error_code" }
```

## Public Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | Liveness check (`200 { ok: true, status: "healthy" }`). |
| `GET` | `/api/ready` | Database readiness + schema version (`200`). |
| `GET` | `/api/meta` | Categories, units, Karachi areas, languages, `demo_mode`, `gemini_configured`. |
| `POST` | `/api/login` | Authenticate `{ name, password }`; sets `HttpOnly; SameSite=Strict` cookie and returns `csrf_token` + user. Rate-limited & lockout-protected (`401`, `429`). |
| `POST` | `/api/register` | Create non-admin account `{ name (email or username), display_name?, role, password (8+ chars, letters + number), service_area, preferred_language }` (`201`, `400`, `409`). |

## Authenticated Shared Endpoints

| Method | Path | Roles | Description |
|---|---|---|---|
| `POST` | `/api/logout` | Any | Revokes session in SQLite and expires cookie (`Max-Age=0`). |
| `GET` | `/api/me` | Any | Current user profile and CSRF token. |
| `GET` | `/api/data` | Any | Complete role-scoped dashboard snapshot (privacy-filtered). |
| `POST` | `/api/password` | Any | Rotate own password `{ current_password, new_password }`; revokes other sessions. |
| `POST` | `/api/profile/language` | Any | Update preferred UI language (`en`, `roman_ur`, `ur`). |
| `POST` | `/api/notifications/read` | Any | Mark current user's notifications read. |
| `GET` | `/api/analytics` | Admin / Donor / Volunteer | Role-scoped DB-derived operational/impact metrics. |

## Beneficiary Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/requests` *(alias `/api/request`)* | Create request `{ description, category, unit, area, quantity, household_size, urgency, language, context_note, ai_consent }`. Detects exact duplicates (`400`) and flags fuzzy duplicates. |
| `PATCH` / `POST` | `/api/requests/{id}` | Owner edits or withdraws (`action: "edit" | "withdraw"`) while `Pending` or `Needs Info`. |
| `POST` | `/api/ai/analyze` *(alias `/api/ai`)* | Requires `consent: true`. Redacts PII, calls Gemini (or deterministic fallback), returns structured JSON summary. Available to `beneficiary` and `admin`. |

## Donor Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/donations` *(alias `/api/donation`)* | Create donation `{ description, category, unit, area, quantity, prepared_at, expires_at, pickup_window, handling_notes }`. Rejects expired/invalid food safety windows (`400`). |
| `POST` | `/api/donations/{id}/withdraw` | Withdraw own unallocated donation (`donor` or `admin`). |

## Admin Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/requests/{id}/review` | Record human decision `{ decision: "Approved"|"Rejected"|"Needs Info"|"Pending", reason, clear_duplicate }`. |
| `GET` | `/api/matches` | Deterministic stock-aware recommendations with 6-factor score breakdown & alternatives. |
| `POST` | `/api/allocate` | Approve allocation `{ request, donation, volunteer, quantity?, reason, pickup_instructions?, idempotency_key? }`. Atomic stock decrement; rejects expired/mismatched/over-allocated requests (`400`/`409`). |
| `POST` | `/api/deliveries/{id}/resolve` | Resolve exception or reassign `{ action: "reassign"|"cancel", volunteer?, restock?, note }`. |
| `POST` | `/api/users` | Provision user account (including `admin`). |
| `POST` | `/api/users/{id}/status` | Enable/disable account `{ is_active: bool }`; disabling revokes active sessions. |
| `GET` | `/api/audit/export` | Download formula-safe CSV audit trail (`text/csv`). |

## Volunteer Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/deliveries/{id}/pickup-confirm` *(alias `/api/pickup`)* | `Assigned -> Pickup Confirmed`. |
| `POST` | `/api/deliveries/{id}/transit` *(alias `/api/transit`)* | `Pickup Confirmed -> In Transit`. |
| `POST` | `/api/deliveries/{id}/deliver` *(alias `/api/deliver`)* | `In Transit -> Delivered`. |
| `POST` | `/api/deliveries/{id}/issue` | Report operational issue `{ note }` (`-> Failed`, alerts admins). |

## HTTP Status Codes
`200 OK`, `201 Created`, `400 Bad Request`, `401 Unauthorized`, `403 Forbidden`, `404 Not Found`, `405 Method Not Allowed`, `409 Conflict`, `413 Payload Too Large`, `415 Unsupported Media Type`, `429 Too Many Requests`, `500 Internal Server Error`.
