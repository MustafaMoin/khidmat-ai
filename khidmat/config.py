"""Environment configuration and domain constants for Khidmat AI."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

CATEGORIES = (
    "cooked_meals",
    "dry_ration",
    "water_beverages",
    "baby_nutrition",
    "hygiene_supplies",
    "medical_essentials",
)

CATEGORY_LABELS = {
    "cooked_meals": "Cooked Meals",
    "dry_ration": "Dry Ration Packs",
    "water_beverages": "Water & Beverages",
    "baby_nutrition": "Baby & Child Nutrition",
    "hygiene_supplies": "Hygiene Supplies",
    "medical_essentials": "Medical Essentials",
}

PERISHABLE_CATEGORIES = {"cooked_meals", "baby_nutrition"}

UNITS = ("meals", "packs", "liters", "kits", "kg")

ROLES = ("admin", "donor", "beneficiary", "volunteer")

REQUEST_STATUSES = (
    "Pending",
    "Needs Info",
    "Approved",
    "Rejected",
    "Partially Allocated",
    "Assigned",
    "Pickup Confirmed",
    "In Transit",
    "Delivered",
    "Withdrawn",
    "Exception",
)

DONATION_STATUSES = (
    "Available",
    "Partially Allocated",
    "Allocated",
    "Expired",
    "Withdrawn",
)

DELIVERY_STATUSES = (
    "Assigned",
    "Pickup Confirmed",
    "In Transit",
    "Delivered",
    "Failed",
    "Cancelled",
)

LANGUAGES = ("en", "ur", "roman_ur")

URGENCY_LABELS = {
    1: "Standard",
    2: "Urgent",
    3: "Critical",
}

# Canonical Karachi service areas & approximate zone adjacency for transparent proximity scoring.
KARACHI_AREAS = (
    "Korangi",
    "Landhi",
    "Malir",
    "Shah Faisal",
    "Gulshan-e-Iqbal",
    "Gulistan-e-Jauhar",
    "Saddar",
    "Lyari",
    "Clifton",
    "DHA",
    "Nazimabad",
    "North Nazimabad",
    "Liaquatabad",
    "Orangi Town",
    "Baldia Town",
    "SITE",
    "Kemari",
    "Federal B Area",
    "Surjani Town",
    "Karachi",
)

AREA_ADJACENCY: dict[str, set[str]] = {
    "korangi": {"landhi", "shah faisal", "malir", "dha", "clifton"},
    "landhi": {"korangi", "malir", "shah faisal"},
    "malir": {"landhi", "shah faisal", "korangi", "gulistan-e-jauhar"},
    "shah faisal": {"korangi", "malir", "gulistan-e-jauhar", "landhi"},
    "gulshan-e-iqbal": {"gulistan-e-jauhar", "federal b area", "liaquatabad", "shah faisal"},
    "gulistan-e-jauhar": {"gulshan-e-iqbal", "shah faisal", "malir"},
    "saddar": {"lyari", "clifton", "dha", "site", "liaquatabad", "kemari"},
    "lyari": {"saddar", "kemari", "site", "baldia town"},
    "clifton": {"dha", "saddar", "korangi", "kemari"},
    "dha": {"clifton", "korangi", "saddar"},
    "nazimabad": {"north nazimabad", "liaquatabad", "federal b area", "site", "orangi town"},
    "north nazimabad": {"nazimabad", "federal b area", "surjani town", "orangi town"},
    "liaquatabad": {"nazimabad", "federal b area", "gulshan-e-iqbal", "saddar"},
    "orangi town": {"site", "baldia town", "nazimabad", "north nazimabad", "surjani town"},
    "baldia town": {"orangi town", "site", "kemari", "lyari"},
    "site": {"orangi town", "baldia town", "nazimabad", "lyari", "saddar"},
    "kemari": {"lyari", "saddar", "baldia town", "clifton"},
    "federal b area": {"north nazimabad", "nazimabad", "liaquatabad", "gulshan-e-iqbal"},
    "surjani town": {"north nazimabad", "orangi town"},
}

# Allocation scoring weights (sum = 100 max base score; documented in ALLOCATION-ENGINE.md).
ALLOCATION_WEIGHTS = {
    "urgency": 30,
    "wait_time": 20,
    "household_need": 10,
    "category_match": 15,
    "area_proximity": 15,
    "fefo_expiry": 10,
}

# Allowed delivery state transitions (explicit human-verified steps).
DELIVERY_TRANSITIONS: dict[str, set[str]] = {
    "Assigned": {"Pickup Confirmed", "Cancelled", "Failed"},
    "Pickup Confirmed": {"In Transit", "Failed", "Cancelled"},
    "In Transit": {"Delivered", "Failed"},
    "Failed": {"Assigned", "Cancelled"},
    "Delivered": set(),
    "Cancelled": set(),
}


def _bool_env(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int, minimum: int = 1, maximum: int = 1_000_000) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        parsed = int(raw.strip())
    except ValueError as exc:
        raise RuntimeError(f"Environment variable {name} must be an integer") from exc
    if parsed < minimum or parsed > maximum:
        raise RuntimeError(f"Environment variable {name} must be between {minimum} and {maximum}")
    return parsed


@dataclass
class Settings:
    app_env: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    db_path: str = "khidmat.db"
    demo_mode: bool = False
    seed_demo_data: bool = False
    admin_username: str = "admin"
    admin_password: str = ""
    secure_cookie: bool = False
    session_ttl_seconds: int = 28800  # 8 hours
    idle_timeout_seconds: int = 7200  # 2 hours
    rate_limit_max_attempts: int = 12
    rate_limit_window_seconds: int = 60
    account_lock_threshold: int = 6
    account_lock_seconds: int = 300
    pbkdf2_iterations: int = 600_000
    trust_proxy: bool = False
    allowed_hosts: tuple[str, ...] = field(default_factory=tuple)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: int = 15
    gemini_max_retries: int = 2
    max_body_bytes: int = 65536
    log_level: str = "INFO"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key.strip())


def load_dotenv_file(env_path: Path | None = None) -> list[str]:
    """Load simple KEY=VALUE pairs from .env without overriding existing environment variables.

    Zero-dependency replacement for python-dotenv. Ignores comments and blank lines.
    """
    target = env_path or (BASE_DIR / ".env")
    if not target.is_file():
        return []
    loaded: list[str] = []
    try:
        raw_lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    for line in raw_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].strip()
        key, val = stripped.split("=", 1)
        key = key.strip()
        if not key or not key.replace("_", "").isalnum() or key[0].isdigit():
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].rstrip()
        if key not in os.environ:
            os.environ[key] = val
            loaded.append(key)
    return loaded


def load_settings() -> Settings:
    if (os.getenv("APP_ENV") or "").strip().lower() != "test" and not _bool_env("SKIP_DOTENV", False):
        load_dotenv_file()

    app_env = (os.getenv("APP_ENV") or "development").strip().lower()
    if app_env not in {"development", "test", "staging", "production"}:
        raise RuntimeError("APP_ENV must be one of: development, test, staging, production")

    demo_mode = _bool_env("DEMO_MODE", False)
    seed_demo_data = _bool_env("SEED_DEMO_DATA", demo_mode)
    secure_cookie = _bool_env("SECURE_COOKIE", app_env == "production")
    allowed_raw = os.getenv("ALLOWED_HOSTS", "").strip()
    allowed_hosts = tuple(h.strip().lower() for h in allowed_raw.split(",") if h.strip())

    # Safety gate: never allow demo accounts with known passwords in production.
    if app_env == "production" and (demo_mode or seed_demo_data):
        raise RuntimeError(
            "Refusing to start: DEMO_MODE=1 is forbidden when APP_ENV=production."
        )

    pbkdf2_default = 210_000 if app_env == "test" else 600_000
    # Respect explicit override while preventing weak values in production.
    pbkdf2_iterations = _int_env("PBKDF2_ITERATIONS", pbkdf2_default, minimum=100_000, maximum=2_000_000)
    if app_env == "production" and pbkdf2_iterations < 310_000:
        raise RuntimeError("PBKDF2_ITERATIONS must be at least 310000 in production.")

    gemini_model = (os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip()
    if not gemini_model or "/" in gemini_model or ".." in gemini_model or "?" in gemini_model:
        raise RuntimeError("GEMINI_MODEL contains invalid characters.")

    return Settings(
        app_env=app_env,
        host=os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1",
        port=_int_env("PORT", 8000, minimum=1, maximum=65535),
        db_path=os.getenv("KHIDMAT_DB", "khidmat.db").strip() or "khidmat.db",
        demo_mode=demo_mode,
        seed_demo_data=seed_demo_data,
        admin_username=(os.getenv("ADMIN_USERNAME") or "admin").strip().lower(),
        admin_password=os.getenv("ADMIN_PASSWORD", ""),
        secure_cookie=secure_cookie,
        session_ttl_seconds=_int_env("SESSION_TTL_SECONDS", 28800, minimum=300, maximum=86400 * 7),
        idle_timeout_seconds=_int_env("IDLE_TIMEOUT_SECONDS", 7200, minimum=300, maximum=86400),
        rate_limit_max_attempts=_int_env("RATE_LIMIT_MAX_ATTEMPTS", 12, minimum=3, maximum=200),
        rate_limit_window_seconds=_int_env("RATE_LIMIT_WINDOW_SECONDS", 60, minimum=10, maximum=3600),
        account_lock_threshold=_int_env("ACCOUNT_LOCK_THRESHOLD", 6, minimum=3, maximum=50),
        account_lock_seconds=_int_env("ACCOUNT_LOCK_SECONDS", 300, minimum=30, maximum=3600),
        pbkdf2_iterations=pbkdf2_iterations,
        trust_proxy=_bool_env("TRUST_PROXY", False),
        allowed_hosts=allowed_hosts,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=gemini_model,
        gemini_timeout_seconds=_int_env("GEMINI_TIMEOUT_SECONDS", 15, minimum=2, maximum=60),
        gemini_max_retries=_int_env("GEMINI_MAX_RETRIES", 2, minimum=0, maximum=4),
        max_body_bytes=_int_env("MAX_BODY_BYTES", 65536, minimum=1024, maximum=1_048_576),
        log_level=(os.getenv("LOG_LEVEL") or "INFO").strip().upper(),
    )
