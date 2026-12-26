"""Strict input validation and food safety helpers (safe under python -O)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import CATEGORIES, KARACHI_AREAS, LANGUAGES, PERISHABLE_CATEGORIES, ROLES, UNITS

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{2,31}$")
_EMAIL_LOGIN_RE = re.compile(r"^[a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,24}$")
_INT_RE = re.compile(r"^[0-9]{1,10}$")


class ValidationError(ValueError):
    """Raised when client-supplied input fails schema or business rules."""

    def __init__(self, message: str, status_code: int = 400, field_name: str | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.field_name = field_name


class AppError(Exception):
    """Domain error mapped cleanly to an HTTP status code."""

    def __init__(self, message: str, status_code: int = 400, code: str = "bad_request"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: datetime | None = None) -> str:
    return (dt or now_utc()).astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso_datetime(value: Any, field_name: str = "timestamp", required: bool = False) -> datetime | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ValidationError(f"{field_name} is required.", field_name=field_name)
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be an ISO-8601 date/time string.", field_name=field_name)
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    # Accept HTML datetime-local format YYYY-MM-DDTHH:MM as UTC (or naive interpreted as UTC+05:00? Prefer explicit UTC / store clean ISO).
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        raw = raw + "T23:59:59+00:00"
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", raw):
        raw = raw + ":00+00:00"
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}", raw):
        raw = raw + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(f"{field_name} is not a valid date/time.", field_name=field_name) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def require_dict(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationError("JSON object required.")
    return value


def reject_unknown_fields(data: dict[str, Any], allowed: set[str]) -> None:
    unknown = set(data.keys()) - allowed
    if unknown:
        sample = ", ".join(sorted(unknown)[:5])
        raise ValidationError(f"Unsupported field(s): {sample}.")


def clean_text(
    value: Any,
    max_len: int,
    field_name: str,
    *,
    required: bool = True,
    min_len: int = 1,
    allow_newlines: bool = False,
) -> str:
    if value is None:
        if required:
            raise ValidationError(f"{field_name} is required.", field_name=field_name)
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be text.", field_name=field_name)
    cleaned = _CONTROL_RE.sub("", value)
    if not allow_newlines:
        cleaned = " ".join(cleaned.replace("\r", " ").replace("\n", " ").split())
    else:
        cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        if required:
            raise ValidationError(f"{field_name} cannot be empty.", field_name=field_name)
        return ""
    if len(cleaned) < min_len:
        raise ValidationError(
            f"{field_name} must be at least {min_len} characters.",
            field_name=field_name,
        )
    if len(cleaned) > max_len:
        raise ValidationError(
            f"{field_name} must not exceed {max_len} characters.",
            field_name=field_name,
        )
    return cleaned


def clean_username(value: Any) -> str:
    if not isinstance(value, str):
        raise ValidationError("Enter a valid email or username.", field_name="name")
    identifier = value.strip().lower()
    if len(identifier) > 100 or ".." in identifier:
        raise ValidationError("Enter a valid email or username (no spaces).", field_name="name")
    if "@" in identifier:
        if not _EMAIL_LOGIN_RE.fullmatch(identifier):
            raise ValidationError("Enter a valid email address.", field_name="name")
        return identifier
    if not _USERNAME_RE.fullmatch(identifier):
        raise ValidationError(
            "Enter a valid email or a username (3 to 32 letters or numbers, no spaces).",
            field_name="name",
        )
    return identifier


def clean_int(
    value: Any,
    field_name: str,
    *,
    minimum: int = 1,
    maximum: int = 10_000,
) -> int:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValidationError(f"{field_name} must be a whole number.", field_name=field_name)
    s = str(value).strip()
    if not _INT_RE.fullmatch(s):
        raise ValidationError(f"{field_name} must be a positive whole number.", field_name=field_name)
    parsed = int(s)
    if parsed < minimum or parsed > maximum:
        raise ValidationError(
            f"{field_name} must be between {minimum} and {maximum}.",
            field_name=field_name,
        )
    return parsed


def clean_bool(value: Any, field_name: str, *, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise ValidationError(f"{field_name} must be true or false.", field_name=field_name)


def clean_enum(
    value: Any,
    allowed: tuple[str, ...] | set[str],
    field_name: str,
    *,
    default: str | None = None,
) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is not None:
            return default
        raise ValidationError(f"{field_name} is required.", field_name=field_name)
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be text.", field_name=field_name)
    v = value.strip()
    if v not in allowed:
        raise ValidationError(
            f"Invalid {field_name}. Allowed: {', '.join(sorted(allowed))}.",
            field_name=field_name,
        )
    return v


def normalize_area(value: Any) -> str:
    area = clean_text(value, 100, "area", min_len=2)
    lookup = {a.casefold(): a for a in KARACHI_AREAS}
    return lookup.get(area.casefold(), area)


def clean_category(value: Any, *, default: str = "cooked_meals") -> str:
    return clean_enum(value, CATEGORIES, "category", default=default)


def clean_unit(value: Any, *, default: str = "meals") -> str:
    return clean_enum(value, UNITS, "unit", default=default)


def clean_language(value: Any, *, default: str = "en") -> str:
    return clean_enum(value, LANGUAGES, "language", default=default)


def clean_role(value: Any, *, allow_admin: bool = False) -> str:
    allowed = set(ROLES) if allow_admin else (set(ROLES) - {"admin"})
    return clean_enum(value, allowed, "role")


def validate_food_safety(
    category: str,
    prepared_at_raw: Any,
    expires_at_raw: Any,
    *,
    require_future_expiry: bool = True,
) -> tuple[str | None, str | None]:
    """Validate preparation & expiry timestamps to block expired or unsafe food."""
    prepared_dt = parse_iso_datetime(prepared_at_raw, "prepared_at", required=False)
    expires_dt = parse_iso_datetime(expires_at_raw, "expires_at", required=False)
    now = now_utc()

    if prepared_dt and prepared_dt > now + timedelta(minutes=10):
        raise ValidationError(
            "Preparation time cannot be in the future.",
            field_name="prepared_at",
        )
    if prepared_dt and expires_dt and expires_dt <= prepared_dt:
        raise ValidationError(
            "Expiry time must be after preparation time.",
            field_name="expires_at",
        )
    if expires_dt and require_future_expiry and expires_dt <= now:
        raise ValidationError(
            "Expired donations cannot be listed for distribution.",
            field_name="expires_at",
        )
    if category in PERISHABLE_CATEGORIES and prepared_dt and not expires_dt:
        # Enforce conservative 6-hour shelf life default warning if caller supplied prep time only.
        max_window = timedelta(hours=6 if category == "cooked_meals" else 48)
        if prepared_dt + max_window <= now:
            raise ValidationError(
                "Prepared perishable items appear past safe distribution window. Provide a valid expiry time.",
                field_name="expires_at",
            )
    if category == "cooked_meals" and prepared_dt and expires_dt:
        if expires_dt - prepared_dt > timedelta(hours=48):
            raise ValidationError(
                "Cooked meals cannot have an expiry window exceeding 48 hours without cold-chain verification.",
                field_name="expires_at",
            )
    return (iso_utc(prepared_dt) if prepared_dt else None, iso_utc(expires_dt) if expires_dt else None)


def is_expired(expires_at: str | None) -> bool:
    if not expires_at:
        return False
    try:
        dt = parse_iso_datetime(expires_at, "expires_at")
    except ValidationError:
        return True
    return bool(dt and dt <= now_utc())


def clean_pagination(params: dict[str, list[str]], default_limit: int = 25, max_limit: int = 100) -> tuple[int, int]:
    raw_page = (params.get("page") or ["1"])[0]
    raw_limit = (params.get("limit") or [str(default_limit)])[0]
    page = clean_int(raw_page, "page", minimum=1, maximum=10_000)
    limit = clean_int(raw_limit, "limit", minimum=1, maximum=max_limit)
    return page, limit


def csv_safe_cell(value: Any) -> str:
    """Neutralize spreadsheet formula injection in exported CSV cells."""
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text
