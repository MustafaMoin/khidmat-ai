# Security Architecture & Assessment

> **Disclaimer:** Khidmat AI implements strong defensive engineering controls verified by automated tests. No independent third-party penetration test or formal security certification has been performed.

## OWASP Risk Controls Implemented

| Risk Area | Control |
|---|---|
| Broken Access Control / IDOR | Strict server-side RBAC on every route; object-level ownership checks for beneficiaries, donors, and volunteers; self-registration blocks `admin`. |
| SQL Injection | 100% parameterized SQLite queries; dynamic identifiers strictly restricted to hardcoded allowlists. |
| Cross-Site Scripting (XSS) | Strict CSP (`default-src 'self'; script-src 'self'; style-src 'self'`), zero inline scripts/handlers/style attributes, HTML escaping (`ui.esc`) on all rendered values. |
| CSRF | `SameSite=Strict` cookie + `Origin` validation + constant-time `X-CSRF-Token` synchronizer header verification on state-changing browser requests. |
| Authentication & Brute Force | PBKDF2-HMAC-SHA256 (`600,000` iterations, random 16-byte salt, constant-time compare, legacy V5 automatic rehash), NIST-aligned password rule (8+ chars, letters + number, common passwords blocked), dummy-hash timing equalization, bounded IP rate limiter, per-account lockout. |
| Session Fixation / Hijacking | Cryptographic 256-bit tokens generated fresh on login; **only SHA-256 hash stored in SQLite**; absolute (8h) and idle (2h) timeouts; `HttpOnly`, `SameSite=Strict`, `Secure` (prod); cookie cleared & DB deleted on logout; password change revokes other sessions. |
| Mass Assignment / Unsafe Inputs | Explicit allowlisted field extraction, strict regex integer/username checks, control-char stripping, `Transfer-Encoding` rejection, payload size cap (64 KiB -> `413`), strict JSON `Content-Type` (`415`). |
| Race Conditions / Stock Integrity | `BEGIN IMMEDIATE` transactions + conditional `UPDATE ... WHERE quantity >= ?` + unique `idempotency_key` preventing double allocation and negative stock. |
| Path Traversal | Static file resolution constrained via `Path.resolve()` prefix check against `STATIC_DIR`. |
| CSV Formula Injection | Exported audit cells prefixed with `'` when starting with `=`, `+`, `-`, `@`, `\t`, or `\r`. |
| Security Headers | `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy`, and `Strict-Transport-Security` (when `SECURE_COOKIE=1`). |
| AI Prompt Injection & Secret Safety | API key passed in `x-goog-api-key` header (server-side only), `<untrusted_request>` delimiters with closing-tag neutralization, strict `responseSchema`, post-response validation sanitizing eligibility claims, PII redaction. |
| Demo Account Exposure | `load_settings()` **refuses to start** when `APP_ENV=production` and `DEMO_MODE=1`. |

## Reporting a Vulnerability
Please report security issues privately to the repository maintainers with reproduction steps rather than opening a public issue containing exploit details or credentials. Rotate any accidentally exposed keys immediately.
