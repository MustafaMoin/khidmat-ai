"""SQLite database layer with WAL mode, foreign keys, versioned migrations, backups, and synthetic demo seeding."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Iterator

from .config import Settings
from .security import generate_handover_code, hash_password
from .validation import iso_utc, now_utc

CURRENT_SCHEMA_VERSION = 2

SCHEMA_V2_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL CHECK (role IN ('admin', 'donor', 'beneficiary', 'volunteer')),
    password TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    preferred_language TEXT NOT NULL DEFAULT 'en' CHECK (preferred_language IN ('en', 'ur', 'roman_ur')),
    service_area TEXT NOT NULL DEFAULT 'Karachi',
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'donor', 'beneficiary', 'volunteer')),
    csrf_token TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref_code TEXT NOT NULL UNIQUE,
    owner INTEGER NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'cooked_meals' CHECK (
        category IN ('cooked_meals', 'dry_ration', 'water_beverages', 'baby_nutrition', 'hygiene_supplies', 'medical_essentials')
    ),
    unit TEXT NOT NULL DEFAULT 'meals' CHECK (unit IN ('meals', 'packs', 'liters', 'kits', 'kg')),
    area TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0 AND quantity <= 10000),
    quantity_allocated INTEGER NOT NULL DEFAULT 0 CHECK (quantity_allocated >= 0 AND quantity_allocated <= quantity),
    household_size INTEGER NOT NULL DEFAULT 4 CHECK (household_size >= 1 AND household_size <= 50),
    urgency INTEGER NOT NULL DEFAULT 1 CHECK (urgency IN (1, 2, 3)),
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'ur', 'roman_ur')),
    status TEXT NOT NULL DEFAULT 'Pending' CHECK (
        status IN (
            'Pending', 'Needs Info', 'Approved', 'Rejected',
            'Partially Allocated', 'Assigned', 'Pickup Confirmed',
            'In Transit', 'Delivered', 'Withdrawn', 'Exception'
        )
    ),
    ai_consent INTEGER NOT NULL DEFAULT 0 CHECK (ai_consent IN (0, 1)),
    ai_summary TEXT,
    ai_source TEXT,
    review_reason TEXT,
    reviewed_by INTEGER,
    reviewed_at TEXT,
    duplicate_of INTEGER,
    context_note TEXT NOT NULL DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (owner) REFERENCES users(id),
    FOREIGN KEY (reviewed_by) REFERENCES users(id),
    FOREIGN KEY (duplicate_of) REFERENCES requests(id)
);

CREATE TABLE IF NOT EXISTS donations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref_code TEXT NOT NULL UNIQUE,
    owner INTEGER NOT NULL,
    description TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'cooked_meals' CHECK (
        category IN ('cooked_meals', 'dry_ration', 'water_beverages', 'baby_nutrition', 'hygiene_supplies', 'medical_essentials')
    ),
    unit TEXT NOT NULL DEFAULT 'meals' CHECK (unit IN ('meals', 'packs', 'liters', 'kits', 'kg')),
    area TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity >= 0 AND quantity <= 10000),
    quantity_initial INTEGER NOT NULL CHECK (quantity_initial > 0 AND quantity_initial <= 10000),
    prepared_at TEXT,
    expires_at TEXT,
    pickup_window TEXT NOT NULL DEFAULT '',
    handling_notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Available' CHECK (
        status IN ('Available', 'Partially Allocated', 'Allocated', 'Expired', 'Withdrawn')
    ),
    is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (owner) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL,
    donation_id INTEGER NOT NULL,
    allocated_quantity INTEGER NOT NULL CHECK (allocated_quantity > 0),
    score REAL NOT NULL DEFAULT 0,
    explanation_json TEXT NOT NULL DEFAULT '{}',
    approval_reason TEXT NOT NULL DEFAULT '',
    approved_by INTEGER NOT NULL,
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL,
    FOREIGN KEY (request_id) REFERENCES requests(id),
    FOREIGN KEY (donation_id) REFERENCES donations(id),
    FOREIGN KEY (approved_by) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref_code TEXT NOT NULL UNIQUE,
    allocation_id INTEGER,
    request_id INTEGER NOT NULL,
    donation_id INTEGER NOT NULL,
    volunteer INTEGER NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    handover_code TEXT NOT NULL,
    pickup_instructions TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Assigned' CHECK (
        status IN ('Assigned', 'Pickup Confirmed', 'In Transit', 'Delivered', 'Failed', 'Cancelled')
    ),
    pickup_confirmed_at TEXT,
    in_transit_at TEXT,
    delivered_at TEXT,
    issue_note TEXT NOT NULL DEFAULT '',
    resolution_note TEXT NOT NULL DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (allocation_id) REFERENCES allocations(id),
    FOREIGN KEY (request_id) REFERENCES requests(id),
    FOREIGN KEY (donation_id) REFERENCES donations(id),
    FOREIGN KEY (volunteer) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    category TEXT NOT NULL DEFAULT 'info',
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    link_panel TEXT NOT NULL DEFAULT 'overview',
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor INTEGER,
    actor_role TEXT NOT NULL DEFAULT 'system',
    event TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT '',
    entity_id INTEGER,
    detail TEXT NOT NULL DEFAULT '',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_requests_status_urgency ON requests(status, urgency DESC, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_requests_owner ON requests(owner, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_requests_category_area ON requests(category, area);
CREATE INDEX IF NOT EXISTS idx_donations_status_expiry ON donations(status, expires_at);
CREATE INDEX IF NOT EXISTS idx_donations_owner ON donations(owner, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_deliveries_volunteer_status ON deliveries(volunteer, status);
CREATE INDEX IF NOT EXISTS idx_deliveries_request ON deliveries(request_id);
CREATE INDEX IF NOT EXISTS idx_deliveries_donation ON deliveries(donation_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_notifications_user_read ON notifications(user_id, is_read, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit(created_at DESC, id DESC);
"""


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class Database:
    """Thread-safe SQLite connection factory with explicit transaction control."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        parent = Path(db_path).parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)

    def _raw_connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        return conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = self._raw_connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self._raw_connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def init_and_migrate(self, settings: Settings) -> None:
        with self.connect() as conn:
            existing_tables = {
                row["name"]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "requests" in existing_tables and "schema_migrations" not in existing_tables:
                self._migrate_legacy_v5(conn)

            conn.executescript(SCHEMA_V2_SQL)

            applied = {
                row["version"]
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }
            now = iso_utc()
            if CURRENT_SCHEMA_VERSION not in applied:
                conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, description, applied_at) VALUES(?, ?, ?)",
                    (CURRENT_SCHEMA_VERSION, "V6 full welfare operations schema with FK, WAL, audit, sessions", now),
                )

            self._ensure_bootstrap_accounts(conn, settings)
            if settings.seed_demo_data:
                self._seed_synthetic_karachi_data(conn)

    def _migrate_legacy_v5(self, conn: sqlite3.Connection) -> None:
        """Preserve any existing V5 tables by renaming before creating V2 schema and copying compatible rows."""
        now = iso_utc()
        legacy_suffix = "_legacy_v5"
        for tbl in ("users", "requests", "donations", "deliveries", "audit"):
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
            ).fetchone()
            if row:
                conn.execute(f"ALTER TABLE {tbl} RENAME TO {tbl}{legacy_suffix}")

        conn.executescript(SCHEMA_V2_SQL)

        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users_legacy_v5'").fetchone():
            for u in conn.execute("SELECT id, name, role, password FROM users_legacy_v5").fetchall():
                conn.execute(
                    """INSERT OR IGNORE INTO users(id, name, display_name, role, password, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (u["id"], u["name"], u["name"].title(), u["role"], u["password"], now, now),
                )
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='requests_legacy_v5'").fetchone():
            for req in conn.execute("SELECT id, owner, description, area, quantity, urgency, status FROM requests_legacy_v5").fetchall():
                mapped_status = "In Transit" if req["status"] == "In transit" else req["status"]
                conn.execute(
                    """INSERT OR IGNORE INTO requests(
                           id, ref_code, owner, description, category, unit, area, quantity,
                           quantity_allocated, household_size, urgency, status, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, 'cooked_meals', 'meals', ?, ?, ?, 4, ?, ?, ?, ?)""",
                    (
                        req["id"],
                        f"REQ-{req['id']:04d}",
                        req["owner"],
                        req["description"],
                        req["area"],
                        req["quantity"],
                        req["quantity"] if mapped_status == "Delivered" else 0,
                        req["urgency"],
                        mapped_status,
                        now,
                        now,
                    ),
                )
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='donations_legacy_v5'").fetchone():
            for don in conn.execute("SELECT id, owner, description, area, quantity FROM donations_legacy_v5").fetchall():
                qty = max(0, don["quantity"])
                conn.execute(
                    """INSERT OR IGNORE INTO donations(
                           id, ref_code, owner, description, category, unit, area, quantity,
                           quantity_initial, status, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, 'cooked_meals', 'meals', ?, ?, ?, ?, ?, ?)""",
                    (
                        don["id"],
                        f"DON-{don['id']:04d}",
                        don["owner"],
                        don["description"],
                        don["area"],
                        qty,
                        max(1, qty),
                        "Available" if qty > 0 else "Allocated",
                        now,
                        now,
                    ),
                )
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='deliveries_legacy_v5'").fetchone():
            for d in conn.execute("SELECT id, request_id, donation_id, volunteer, status FROM deliveries_legacy_v5").fetchall():
                mapped_status = "In Transit" if d["status"] == "In transit" else d["status"]
                conn.execute(
                    """INSERT OR IGNORE INTO deliveries(
                           id, ref_code, request_id, donation_id, volunteer, quantity,
                           handover_code, status, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)""",
                    (
                        d["id"],
                        f"DEL-{d['id']:04d}",
                        d["request_id"],
                        d["donation_id"],
                        d["volunteer"],
                        generate_handover_code(),
                        mapped_status,
                        now,
                        now,
                    ),
                )
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_legacy_v5'").fetchone():
            for a in conn.execute("SELECT actor, event, created FROM audit_legacy_v5").fetchall():
                conn.execute(
                    "INSERT INTO audit(actor, actor_role, event, detail, created_at) VALUES(?, 'legacy', ?, 'Migrated from V5', ?)",
                    (a["actor"], a["event"], a["created"] or now),
                )
        for tbl in ("users", "requests", "donations", "deliveries", "audit"):
            conn.execute(f"DROP TABLE IF EXISTS {tbl}{legacy_suffix}")
        conn.execute(
            "INSERT OR IGNORE INTO schema_migrations(version, description, applied_at) VALUES(1, 'Migrated legacy V5 schema', ?)",
            (now,),
        )

    def _ensure_bootstrap_accounts(self, conn: sqlite3.Connection, settings: Settings) -> None:
        now = iso_utc()
        if settings.demo_mode:
            demo_users = [
                ("admin", "Operations Lead (Demo)", "admin", "Karachi"),
                ("donor", "Al-Khair Kitchen (Demo)", "donor", "Gulshan-e-Iqbal"),
                ("beneficiary", "Household Member (Demo)", "beneficiary", "Korangi"),
                ("volunteer", "Bilal Q. — Rider (Demo)", "volunteer", "Korangi"),
            ]
            for name, display_name, role, area in demo_users:
                exists = conn.execute("SELECT 1 FROM users WHERE name = ?", (name,)).fetchone()
                if not exists:
                    conn.execute(
                        """INSERT INTO users(name, display_name, role, password, service_area, is_demo, created_at, updated_at)
                           VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
                        (
                            name,
                            display_name,
                            role,
                            hash_password("Demo12345!", iterations=settings.pbkdf2_iterations),
                            area,
                            now,
                            now,
                        ),
                    )
        elif settings.admin_password:
            exists = conn.execute("SELECT 1 FROM users WHERE name = ?", (settings.admin_username,)).fetchone()
            if not exists:
                conn.execute(
                    """INSERT INTO users(name, display_name, role, password, service_area, is_demo, created_at, updated_at)
                       VALUES (?, 'Administrator', 'admin', ?, 'Karachi', 0, ?, ?)""",
                    (
                        settings.admin_username,
                        hash_password(settings.admin_password, iterations=settings.pbkdf2_iterations),
                        now,
                        now,
                    ),
                )

    def _seed_synthetic_karachi_data(self, conn: sqlite3.Connection) -> None:
        """Seed clearly labeled synthetic Karachi welfare operations records once on an empty DB."""
        if conn.execute("SELECT COUNT(*) AS n FROM requests").fetchone()["n"] > 0:
            return
        if conn.execute("SELECT COUNT(*) AS n FROM donations").fetchone()["n"] > 0:
            return

        now_dt = now_utc()
        now = iso_utc(now_dt)

        def _get_or_create_demo_user(name: str, display: str, role: str, area: str, lang: str = "en") -> int:
            row = conn.execute("SELECT id FROM users WHERE name = ?", (name,)).fetchone()
            if row:
                return int(row["id"])
            cur = conn.execute(
                """INSERT INTO users(name, display_name, role, password, preferred_language, service_area, is_demo, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (name, display, role, hash_password("Demo12345!", iterations=210_000), lang, area, now, now),
            )
            return int(cur.lastrowid)

        admin_id = _get_or_create_demo_user("admin", "Operations Lead (Demo)", "admin", "Karachi")
        donor1 = _get_or_create_demo_user("donor", "Al-Khair Kitchen (Demo)", "donor", "Gulshan-e-Iqbal")
        donor2 = _get_or_create_demo_user("donor_saddar", "Saddar Community Bakery (Demo)", "donor", "Saddar")
        ben1 = _get_or_create_demo_user("beneficiary", "Household Member (Demo)", "beneficiary", "Korangi")
        ben2 = _get_or_create_demo_user("ben_lyari", "Synthetic Household B (Demo)", "beneficiary", "Lyari", "roman_ur")
        ben3 = _get_or_create_demo_user("ben_orangi", "Synthetic Household C (Demo)", "beneficiary", "Orangi Town", "ur")
        vol1 = _get_or_create_demo_user("volunteer", "Bilal Q. — Rider (Demo)", "volunteer", "Korangi")
        vol2 = _get_or_create_demo_user("volunteer_east", "Sana R. — Dispatch (Demo)", "volunteer", "Gulshan-e-Iqbal")

        # Synthetic donations (including perishable cooked meals with future FEFO expiry & 1 expired safety example).
        donations_seed = [
            (
                "DON-1001", donor1,
                "[SYNTHETIC DEMO] Freshly packed daal-chawal dinner boxes",
                "cooked_meals", "meals", "Korangi", 40, 60,
                iso_utc(now_dt - timedelta(hours=1)), iso_utc(now_dt + timedelta(hours=5)),
                "Today 18:00 - 21:00 PKT", "Keep insulated; distribute within 5 hours.",
                "Partially Allocated", now_dt - timedelta(hours=2),
            ),
            (
                "DON-1002", donor1,
                "[SYNTHETIC DEMO] Monthly dry ration bags (flour, rice, lentils, oil)",
                "dry_ration", "packs", "Gulshan-e-Iqbal", 25, 25,
                None, iso_utc(now_dt + timedelta(days=90)),
                "Daily 09:00 - 17:00 PKT", "Store in dry cool area.",
                "Available", now_dt - timedelta(days=1),
            ),
            (
                "DON-1003", donor2,
                "[SYNTHETIC DEMO] Clean drinking water 5L bottles",
                "water_beverages", "liters", "Lyari", 80, 100,
                None, iso_utc(now_dt + timedelta(days=120)),
                "Weekdays 10:00 - 18:00 PKT", "Sealed caps verified before pickup.",
                "Partially Allocated", now_dt - timedelta(days=2),
            ),
            (
                "DON-1004", donor2,
                "[SYNTHETIC DEMO] Infant porridge and nutrition kits",
                "baby_nutrition", "kits", "Saddar", 14, 14,
                None, iso_utc(now_dt + timedelta(days=45)),
                "Mon-Sat 11:00 - 16:00 PKT", "Check batch seal at handover.",
                "Available", now_dt - timedelta(hours=14),
            ),
            (
                "DON-1005", donor1,
                "[SYNTHETIC DEMO] Family hygiene soap & sanitizer kits",
                "hygiene_supplies", "kits", "Orangi Town", 30, 30,
                None, iso_utc(now_dt + timedelta(days=180)),
                "Daily 10:00 - 16:00 PKT", "Standard dry packaging.",
                "Available", now_dt - timedelta(days=3),
            ),
            (
                "DON-1006", donor2,
                "[SYNTHETIC DEMO] Expired cooked lunch trays (blocked safety demo)",
                "cooked_meals", "meals", "Landhi", 0, 10,
                iso_utc(now_dt - timedelta(hours=18)), iso_utc(now_dt - timedelta(hours=2)),
                "Closed", "Automatically blocked from allocation after expiry.",
                "Expired", now_dt - timedelta(hours=18),
            ),
        ]
        don_ids = {}
        for ref, owner, desc, cat, unit, area, qty, qty_init, prep, exp, window, notes, status, created_dt in donations_seed:
            cur = conn.execute(
                """INSERT INTO donations(
                       ref_code, owner, description, category, unit, area, quantity, quantity_initial,
                       prepared_at, expires_at, pickup_window, handling_notes, status, is_demo, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (ref, owner, desc, cat, unit, area, qty, qty_init, prep, exp, window, notes, status, iso_utc(created_dt), now),
            )
            don_ids[ref] = int(cur.lastrowid)

        # Synthetic beneficiary requests across EN, Roman Urdu, and Urdu script.
        requests_seed = [
            (
                "REQ-1001", ben1,
                "[SYNTHETIC DEMO] Evening cooked meals needed for a family of 6 in Korangi No. 4",
                "cooked_meals", "meals", "Korangi", 12, 0, 6, 3, "en", "Approved",
                "Approved for meal support after desk verification.", admin_id, now_dt - timedelta(hours=9),
                "No dietary restrictions reported.",
            ),
            (
                "REQ-1002", ben2,
                "[SYNTHETIC DEMO] Ghr mein mahine ka dry ration chahiye, 5 afrad hain, Lyari zone",
                "dry_ration", "packs", "Lyari", 4, 0, 5, 2, "roman_ur", "Pending",
                None, None, now_dt - timedelta(hours=16),
                "Roman Urdu sample request for triage demo.",
            ),
            (
                "REQ-1003", ben3,
                "[SYNTHETIC DEMO] اورنگی ٹاؤن میں پانچ افراد کے لیے بچوں کی غذائی اشیاء اور دودھ درکار ہے",
                "baby_nutrition", "kits", "Orangi Town", 3, 0, 5, 3, "ur", "Pending",
                None, None, now_dt - timedelta(hours=5),
                "Urdu RTL sample request for multilingual AI demo.",
            ),
            (
                "REQ-1004", ben1,
                "[SYNTHETIC DEMO] Cooked dinner meals for elderly neighbors (2 households)",
                "cooked_meals", "meals", "Korangi", 8, 8, 4, 2, "en", "In Transit",
                "Approved and allocated from Al-Khair Kitchen.", admin_id, now_dt - timedelta(hours=12),
                "Ground-floor handover preferred.",
            ),
            (
                "REQ-1005", ben2,
                "[SYNTHETIC DEMO] Clean drinking water supply for household of 7",
                "water_beverages", "liters", "Lyari", 20, 20, 7, 2, "en", "Delivered",
                "Delivered and confirmed with handover code.", admin_id, now_dt - timedelta(days=2),
                "Completed synthetic delivery.",
            ),
            (
                "REQ-1006", ben1,
                "[SYNTHETIC DEMO] Cooked meals support for temporary guests",
                "cooked_meals", "meals", "Korangi", 12, 12, 6, 1, "en", "Delivered",
                "Fulfilled from Korangi batch.", admin_id, now_dt - timedelta(days=4),
                "Completed synthetic record for trend analytics.",
            ),
            (
                "REQ-1007", ben3,
                "[SYNTHETIC DEMO] Family hygiene kits needed near Orangi sector",
                "hygiene_supplies", "kits", "Orangi Town", 2, 0, 4, 1, "en", "Needs Info",
                "Please confirm approximate pickup point landmark without sharing house number.", admin_id, now_dt - timedelta(hours=28),
                "Awaiting general landmark clarification.",
            ),
        ]
        req_ids = {}
        for ref, owner, desc, cat, unit, area, qty, q_alloc, hh, urg, lang, status, reason, rev_by, created_dt, note in requests_seed:
            cur = conn.execute(
                """INSERT INTO requests(
                       ref_code, owner, description, category, unit, area, quantity, quantity_allocated,
                       household_size, urgency, language, status, review_reason, reviewed_by, reviewed_at,
                       context_note, is_demo, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (
                    ref, owner, desc, cat, unit, area, qty, q_alloc, hh, urg, lang, status,
                    reason, rev_by, iso_utc(created_dt + timedelta(hours=1)) if rev_by else None,
                    note, iso_utc(created_dt), now,
                ),
            )
            req_ids[ref] = int(cur.lastrowid)

        # Synthetic allocations & deliveries mirroring real operational pipeline.
        alloc_specs = [
            ("REQ-1004", "DON-1001", 8, 86.0, "Same area, perishable FEFO priority, urgent wait time", vol1, "In Transit", now_dt - timedelta(hours=3)),
            ("REQ-1005", "DON-1003", 20, 82.5, "Same area water match, large household", vol2, "Delivered", now_dt - timedelta(days=1, hours=20)),
            ("REQ-1006", "DON-1001", 12, 78.0, "Exact area meal match, fulfilled from earlier batch", vol1, "Delivered", now_dt - timedelta(days=3, hours=12)),
        ]
        for idx, (rref, dref, qty, score, reason, vol_id, status, ts) in enumerate(alloc_specs, start=1):
            cur = conn.execute(
                """INSERT INTO allocations(request_id, donation_id, allocated_quantity, score, explanation_json, approval_reason, approved_by, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    req_ids[rref], don_ids[dref], qty, score,
                    json.dumps({"total": score, "factors": {"summary": reason}}),
                    reason, admin_id, iso_utc(ts),
                ),
            )
            alloc_id = int(cur.lastrowid)
            conn.execute(
                """INSERT INTO deliveries(
                       ref_code, allocation_id, request_id, donation_id, volunteer, quantity,
                       handover_code, pickup_instructions, status, pickup_confirmed_at, in_transit_at,
                       delivered_at, is_demo, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (
                    f"DEL-{1000 + idx}",
                    alloc_id,
                    req_ids[rref],
                    don_ids[dref],
                    vol_id,
                    qty,
                    generate_handover_code(),
                    "Verify container seal and confirm handover code on delivery.",
                    status,
                    iso_utc(ts + timedelta(minutes=25)) if status in {"In Transit", "Delivered"} else None,
                    iso_utc(ts + timedelta(minutes=45)) if status in {"In Transit", "Delivered"} else None,
                    iso_utc(ts + timedelta(hours=2)) if status == "Delivered" else None,
                    iso_utc(ts),
                    now,
                ),
            )

        # Seed initial notifications & audit entries.
        conn.execute(
            """INSERT INTO notifications(user_id, category, title, message, link_panel, created_at)
               VALUES (?, 'alert', 'Synthetic demo data loaded', 'All preloaded records represent fictional Karachi operations for demonstration only.', 'overview', ?)""",
            (admin_id, now),
        )
        conn.execute(
            """INSERT INTO notifications(user_id, category, title, message, link_panel, created_at)
               VALUES (?, 'safety', 'Expired batch auto-blocked', 'DON-1006 (Landhi cooked trays) expired and is excluded from allocation recommendations.', 'donations', ?)""",
            (admin_id, now),
        )
        conn.execute(
            """INSERT INTO notifications(user_id, category, title, message, link_panel, created_at)
               VALUES (?, 'task', 'Active delivery in transit', 'DEL-1001 is currently In Transit for Korangi meal support.', 'tasks', ?)""",
            (vol1, now),
        )
        conn.execute(
            """INSERT INTO audit(actor, actor_role, event, entity_type, entity_id, detail, created_at)
               VALUES (?, 'system', 'demo_seed', 'system', NULL, 'Seeded clearly labeled synthetic Karachi welfare dataset', ?)""",
            (admin_id, now),
        )


def backup_sqlite_db(source_path: str, destination_path: str) -> str:
    """Create a transactionally consistent hot backup using SQLite's online backup API."""
    dest = Path(destination_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(source_path, timeout=15.0)
    dst_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    return str(dest)
