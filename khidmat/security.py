"""Security utilities: password hashing, password policy, rate limiting, PII redaction, CSP headers."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from typing import Any

# Password policy constants (OWASP-aligned).
COMMON_WEAK_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789", "1234567890",
    "qwerty123", "admin123", "admin1234", "welcome1", "letmein123", "khidmat123",
}

# Patterns for PII redaction before sending text to external AI services.
_CNIC_RE = re.compile(r"\b\d{5}[-\s]?\d{7}[-\s]?\d\b")
_PK_PHONE_RE = re.compile(r"(?<!\w)(?:\+?92[-\s]?|0)3\d{2}[-\s]?\d{7}(?!\w)")
_LANDLINE_RE = re.compile(r"(?<!\w)(?:\+?92[-\s]?|0)\d{2,3}[-\s]?\d{7,8}(?!\w)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_STREET_ADDR_RE = re.compile(
    r"\b(?:house|flat|apt|apartment|plot|gali|street|st|house\s*no|flat\s*no|makan)\s*(?:no\.?|#|:)?\s*[A-Za-z0-9/\-]{1,12}\b",
    re.IGNORECASE,
)
_SELF_ID_RE = re.compile(
    r"\b(?:[Mm]y\s+name\s+is|[Mm]era\s+naam|[Ii]\s+am|[Mm]ain)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\b"
)


def hash_password(password: str, *, iterations: int = 600_000, salt_hex: str | None = None) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 storing format 'pbkdf2_sha256$iterations$salt$hash'."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest}"


def verify_password(password: str, stored_hash: str) -> tuple[bool, bool]:
    """Verify password against stored hash (supports legacy V5 'salt:hex').

    Returns (is_valid, needs_rehash).
    """
    if not password or not stored_hash or len(password) > 256:
        return False, False
    try:
        if stored_hash.startswith("pbkdf2_sha256$"):
            _, iter_s, salt_hex, expected = stored_hash.split("$", 3)
            iterations = int(iter_s)
            if iterations < 100_000 or iterations > 5_000_000:
                return False, False
            actual = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), iterations
            ).hex()
            valid = hmac.compare_digest(actual, expected)
            return valid, (valid and iterations < 600_000)
        # Legacy V5 format: "<salt_hex>:<sha256_hex>" at 210,000 iterations.
        if ":" in stored_hash:
            salt_hex, expected = stored_hash.split(":", 1)
            actual = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 210_000
            ).hex()
            valid = hmac.compare_digest(actual, expected)
            return valid, valid
    except (ValueError, TypeError):
        return False, False
    return False, False


def validate_password_strength(password: Any) -> str:
    if not isinstance(password, str):
        raise ValueError("Password must be text.")
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters long.")
    if len(password) > 128:
        raise ValueError("Password must not exceed 128 characters.")
    if password.lower() in COMMON_WEAK_PASSWORDS:
        raise ValueError("Password is too common. Choose a stronger password.")
    classes = sum([
        bool(re.search(r"[a-z]", password)),
        bool(re.search(r"[A-Z]", password)),
        bool(re.search(r"[0-9]", password)),
        bool(re.search(r"[^A-Za-z0-9]", password)),
    ])
    if classes < 3:
        raise ValueError("Password must include at least 3 of: lowercase, uppercase, digits, symbols.")
    return password


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def generate_handover_code() -> str:
    """Short non-PII synthetic handover code to confirm physical delivery."""
    return f"KH-{secrets.randbelow(900000) + 100000}"


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Redact common Pakistani & general personal identifiers before AI submission."""
    redacted = text
    found: list[str] = []

    def _sub(pattern: re.Pattern[str], label: str, replacement: str) -> None:
        nonlocal redacted
        redacted, count = pattern.subn(replacement, redacted)
        if count and label not in found:
            found.append(label)

    _sub(_CNIC_RE, "cnic", "[REDACTED_CNIC]")
    _sub(_PK_PHONE_RE, "phone", "[REDACTED_PHONE]")
    _sub(_LANDLINE_RE, "phone", "[REDACTED_PHONE]")
    _sub(_EMAIL_RE, "email", "[REDACTED_EMAIL]")
    _sub(_STREET_ADDR_RE, "address", "[REDACTED_ADDRESS]")
    _sub(_SELF_ID_RE, "name", "[REDACTED_NAME]")
    return redacted, found


class RateLimiter:
    """Bounded thread-safe sliding-window rate limiter with stale bucket cleanup."""

    def __init__(self, max_attempts: int = 12, window_seconds: int = 60, max_buckets: int = 5000):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_buckets = max_buckets
        self._buckets: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, *, consume: bool = True) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if len(self._buckets) > self.max_buckets:
                stale_keys = [k for k, v in self._buckets.items() if not v or v[-1] < cutoff]
                for k in stale_keys:
                    self._buckets.pop(k, None)
                if len(self._buckets) > self.max_buckets:
                    # Drop oldest bucket to keep memory strictly bounded.
                    oldest = min(self._buckets.items(), key=lambda item: item[1][-1] if item[1] else 0.0)[0]
                    self._buckets.pop(oldest, None)

            attempts = [t for t in self._buckets.get(key, []) if t > cutoff]
            if len(attempts) >= self.max_attempts:
                self._buckets[key] = attempts
                retry_after = max(1, int(self.window_seconds - (now - attempts[0])) + 1)
                return False, retry_after
            if consume:
                attempts.append(now)
            if attempts:
                self._buckets[key] = attempts
            else:
                self._buckets.pop(key, None)
            return True, 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._buckets.pop(key, None)


def build_security_headers(*, is_html: bool = False, secure_cookie: bool = False) -> list[tuple[str, str]]:
    """Strict defense-in-depth HTTP headers with NO 'unsafe-inline'."""
    csp = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self'; "
        "img-src 'self' data:; "
        "font-src 'self'; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "object-src 'none'"
    )
    headers = [
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "no-referrer"),
        ("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"),
        ("Cross-Origin-Opener-Policy", "same-origin"),
        ("Cross-Origin-Resource-Policy", "same-origin"),
        ("Content-Security-Policy", csp),
    ]
    if secure_cookie:
        headers.append(("Strict-Transport-Security", "max-age=31536000; includeSubDomains"))
    if is_html:
        headers.append(("Cache-Control", "no-store"))
    return headers


def constant_time_equal(a: str | None, b: str | None) -> bool:
    if not isinstance(a, str) or not isinstance(b, str):
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def safe_error_payload(message: str, code: str = "error", extra: dict[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": False, "error": message, "code": code}
    if extra:
        payload.update(extra)
    return payload
