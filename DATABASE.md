> **December 27 release update** — Vercel production now runs on Neon PostgreSQL with private admin access and fixture accounts disabled. Earlier preview details below are historical. The delivery endpoint requires the recipient’s `handover_code`. See the [current walkthrough](demo/Khidmat-AI-Karachi.mp4) and [README](README.md).

# Database Design (`SQLite 3`, Schema v2)

Khidmat AI uses SQLite with:
- `PRAGMA journal_mode = WAL` (concurrent reads alongside serialized writes)
- `PRAGMA foreign_keys = ON` (referential integrity)
- `PRAGMA busy_timeout = 5000`
- `PRAGMA synchronous = NORMAL`
- Explicit `BEGIN IMMEDIATE` transactions in `Database.transaction()` to eliminate stock race conditions.

## Entity Relationship Diagram

```mermaid
erDiagram
    users ||--o{ sessions : authenticates
    users ||--o{ requests : submits
    users ||--o{ donations : offers
    users ||--o{ notifications : receives
    users ||--o{ audit : performs
    requests ||--o{ allocations : receives
    donations ||--o{ allocations : supplies
    allocations ||--o| deliveries : dispatches
    requests ||--o{ deliveries : fulfilled_by
    donations ||--o{ deliveries : sourced_from
    users ||--o{ deliveries : assigned_volunteer
```

## Core Tables

| Table | Purpose & Key Constraints |
|---|---|
| `schema_migrations` | Tracks applied schema versions (`version = 2`). |
| `users` | Accounts with case-insensitive unique `name`, `role CHECK`, `password` (`pbkdf2_sha256$...`), `is_active`, `failed_attempts`, `locked_until`, `is_demo`. |
| `sessions` | Persisted server sessions storing **SHA-256 `token_hash`** (never raw cookie token), `csrf_token`, `last_seen_at`, `expires_at`. Cascades on user deletion. |
| `requests` | Welfare requests with `ref_code`, `category`/`unit`/`status`/`urgency CHECK`, `quantity_allocated <= quantity`, `household_size`, `language`, `ai_consent`, `ai_summary`, `ai_source`, `review_reason`, `duplicate_of`, `is_demo`, timestamps. |
| `donations` | Inventory batches with `ref_code`, `quantity >= 0`, `quantity_initial > 0`, `prepared_at`, `expires_at`, `pickup_window`, `handling_notes`, `status CHECK`, `is_demo`, timestamps. |
| `allocations` | Immutable human-approved match decisions recording `score`, `explanation_json`, `approval_reason`, `approved_by`, and unique `idempotency_key`. |
| `deliveries` | Fulfillment records with `ref_code`, `handover_code`, `status CHECK`, lifecycle timestamps (`pickup_confirmed_at`, `in_transit_at`, `delivered_at`), `issue_note`, `resolution_note`. |
| `notifications` | In-app role-scoped alerts and status updates. |
| `audit` | Append-only event log (`actor`, `actor_role`, `event`, `entity_type`, `entity_id`, `detail`, `ip_address`, `created_at`). |

## Indexes
- `idx_requests_status_urgency(status, urgency DESC, created_at ASC)`
- `idx_requests_owner(owner, created_at DESC)`
- `idx_requests_category_area(category, area)`
- `idx_donations_status_expiry(status, expires_at)`
- `idx_donations_owner(owner, created_at DESC)`
- `idx_deliveries_volunteer_status(volunteer, status)`
- `idx_deliveries_request(request_id)`, `idx_deliveries_donation(donation_id)`
- `idx_sessions_expires(expires_at)`, `idx_sessions_user(user_id)`
- `idx_notifications_user_read(user_id, is_read, created_at DESC)`
- `idx_audit_created(created_at DESC, id DESC)`

## Migrations
When started against an older Khidmat AI V5 database lacking `schema_migrations`, `Database.init_and_migrate()` automatically backs up/renames legacy tables (`*_legacy_v5`), creates Schema v2, copies compatible users, requests, donations, deliveries, and audit rows, and records version `1` and `2`.

## Backup & Restore

Hot WAL-safe online backup using the built-in CLI (uses SQLite's `Connection.backup` API):
```bash
python app.py backup backups/khidmat-2026-12-27.db
```
Restore by stopping the server, verifying the backup (`PRAGMA integrity_check;`), replacing `KHIDMAT_DB`, removing stale `-wal`/`-shm` sidecars, and restarting.
