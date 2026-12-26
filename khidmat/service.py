"""Domain service layer for Khidmat AI — all business logic separated from HTTP transport."""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from .ai import analyze_welfare_request
from .allocation import detect_potential_duplicates, generate_recommendations, score_match_pair
from .config import (
    CATEGORIES,
    CATEGORY_LABELS,
    DELIVERY_TRANSITIONS,
    KARACHI_AREAS,
    LANGUAGES,
    PERISHABLE_CATEGORIES,
    ROLES,
    Settings,
    UNITS,
    URGENCY_LABELS,
)
from .db import Database, hash_session_token
from .security import (
    RateLimiter,
    generate_handover_code,
    generate_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from .validation import (
    AppError,
    ValidationError,
    clean_bool,
    clean_category,
    clean_enum,
    clean_int,
    clean_language,
    clean_role,
    clean_text,
    clean_unit,
    clean_username,
    csv_safe_cell,
    is_expired,
    iso_utc,
    normalize_area,
    now_utc,
    parse_iso_datetime,
    require_dict,
    validate_food_safety,
)

# Pre-computed dummy hash to equalize timing on unknown usernames.
_DUMMY_HASH = hash_password("NonExistent!TimingShield#9", iterations=210_000)


def _row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _next_ref(conn: sqlite3.Connection, table: str, prefix: str) -> str:
    row = conn.execute(f"SELECT COALESCE(MAX(id), 0) + 1 AS next_id FROM {table}").fetchone()
    return f"{prefix}-{int(row['next_id']) + 1000:04d}"


class KhidmatService:
    """Core welfare operations service usable from HTTP, WSGI, CLI, or tests."""

    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings
        self.login_limiter = RateLimiter(
            max_attempts=settings.rate_limit_max_attempts,
            window_seconds=settings.rate_limit_window_seconds,
        )
        self.register_limiter = RateLimiter(max_attempts=8, window_seconds=300)
        self.ai_limiter = RateLimiter(max_attempts=20, window_seconds=60)

    def _audit(
        self,
        conn: sqlite3.Connection,
        actor_id: int | None,
        actor_role: str,
        event: str,
        entity_type: str = "",
        entity_id: int | None = None,
        detail: str = "",
        ip_address: str = "",
    ) -> None:
        conn.execute(
            """INSERT INTO audit(actor, actor_role, event, entity_type, entity_id, detail, ip_address, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (actor_id, actor_role, event, entity_type, entity_id, detail[:500], ip_address[:64], iso_utc()),
        )

    def _notify(
        self,
        conn: sqlite3.Connection,
        user_id: int,
        category: str,
        title: str,
        message: str,
        link_panel: str = "overview",
    ) -> None:
        conn.execute(
            """INSERT INTO notifications(user_id, category, title, message, link_panel, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (user_id, category, title[:120], message[:400], link_panel[:40], iso_utc()),
        )

    def _notify_admins(
        self,
        conn: sqlite3.Connection,
        category: str,
        title: str,
        message: str,
        link_panel: str = "overview",
    ) -> None:
        admins = conn.execute("SELECT id FROM users WHERE role = 'admin' AND is_active = 1").fetchall()
        for a in admins:
            self._notify(conn, int(a["id"]), category, title, message, link_panel)

    def _refresh_expired_donations(self, conn: sqlite3.Connection) -> int:
        """Auto-mark expired available donations so they never surface as allocatable."""
        now_iso = iso_utc()
        rows = conn.execute(
            """SELECT id, ref_code, owner FROM donations
               WHERE status IN ('Available', 'Partially Allocated')
                 AND expires_at IS NOT NULL AND expires_at <= ?""",
            (now_iso,),
        ).fetchall()
        for r in rows:
            conn.execute(
                "UPDATE donations SET status = 'Expired', updated_at = ? WHERE id = ?",
                (now_iso, r["id"]),
            )
            self._audit(
                conn, None, "system", "donation.auto_expired", "donation", int(r["id"]),
                f"{r['ref_code']} expired and blocked from allocation",
            )
            self._notify(
                conn, int(r["owner"]), "safety",
                f"Donation {r['ref_code']} expired",
                "This donation passed its safe distribution window and was automatically removed from matching.",
                "donations",
            )
        return len(rows)

    def _prune_sessions(self, conn: sqlite3.Connection) -> None:
        now_iso = iso_utc()
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso,))

    # ── Metadata & Health ─────────────────────────────────────────────────

    def health(self) -> dict[str, Any]:
        return {"ok": True, "status": "healthy", "time": iso_utc()}

    def readiness(self) -> dict[str, Any]:
        with self.db.connect() as conn:
            conn.execute("SELECT 1").fetchone()
            schema_v = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()["v"]
        return {"ok": True, "status": "ready", "schema_version": schema_v, "time": iso_utc()}

    def get_meta(self) -> dict[str, Any]:
        return {
            "categories": [{"id": c, "label": CATEGORY_LABELS[c], "perishable": c in PERISHABLE_CATEGORIES} for c in CATEGORIES],
            "units": list(UNITS),
            "karachi_areas": list(KARACHI_AREAS),
            "languages": [
                {"id": "en", "label": "English", "dir": "ltr"},
                {"id": "roman_ur", "label": "Roman Urdu", "dir": "ltr"},
                {"id": "ur", "label": "اردو", "dir": "rtl"},
            ],
            "urgency_levels": [{"id": k, "label": v} for k, v in URGENCY_LABELS.items()],
            "demo_mode": self.settings.demo_mode,
            "gemini_configured": self.settings.gemini_configured,
            "gemini_model": self.settings.gemini_model if self.settings.gemini_configured else None,
            "registration_enabled": True,
        }

    # ── Authentication & Sessions ─────────────────────────────────────────

    def login(self, payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        allowed, retry_after = self.login_limiter.allow(f"ip:{ip_address}")
        if not allowed:
            raise AppError(
                f"Too many sign-in attempts. Please retry in {retry_after} seconds.",
                status_code=429,
                code="rate_limited",
            )

        data = require_dict(payload)
        raw_name = data.get("name")
        raw_pw = data.get("password")
        if not isinstance(raw_name, str) or not isinstance(raw_pw, str) or not raw_name.strip() or len(raw_pw) > 256:
            raise AppError("Invalid username or password.", status_code=401, code="invalid_credentials")

        name = raw_name.strip().lower()
        now_dt = now_utc()
        now_str = iso_utc(now_dt)

        with self.db.transaction() as conn:
            self._prune_sessions(conn)
            user = conn.execute("SELECT * FROM users WHERE name = ?", (name,)).fetchone()
            if not user:
                verify_password(raw_pw, _DUMMY_HASH)
                raise AppError("Invalid username or password.", status_code=401, code="invalid_credentials")

            if not int(user["is_active"]):
                raise AppError("This account has been deactivated. Contact operations admin.", status_code=403, code="account_disabled")

            locked_until = parse_iso_datetime(user["locked_until"]) if user["locked_until"] else None
            if locked_until and locked_until > now_dt:
                secs = max(1, int((locked_until - now_dt).total_seconds()))
                raise AppError(
                    f"Account temporarily locked after repeated failures. Try again in {secs} seconds.",
                    status_code=429,
                    code="account_locked",
                )

            ok, needs_rehash = verify_password(raw_pw, user["password"])
            if not ok:
                fails = int(user["failed_attempts"]) + 1
                lock_str = None
                if fails >= self.settings.account_lock_threshold:
                    lock_str = iso_utc(now_dt + timedelta(seconds=self.settings.account_lock_seconds))
                conn.execute(
                    "UPDATE users SET failed_attempts = ?, locked_until = ?, updated_at = ? WHERE id = ?",
                    (fails, lock_str, now_str, user["id"]),
                )
                self._audit(
                    conn, int(user["id"]), user["role"], "auth.login_failed", "user", int(user["id"]),
                    f"Failed attempt #{fails}" + (" (locked)" if lock_str else ""), ip_address,
                )
                # Commit happens even before raising? Wait: raising inside transaction rolls back!
                # Return failure tuple instead so lockout counter persists cleanly.
                fail_msg = (
                    f"Account locked for {self.settings.account_lock_seconds // 60} minutes due to repeated failed attempts."
                    if lock_str
                    else "Invalid username or password."
                )
                fail_code = 429 if lock_str else 401
                result = {"_error": fail_msg, "_status": fail_code}
            else:
                new_pw_hash = (
                    hash_password(raw_pw, iterations=self.settings.pbkdf2_iterations)
                    if needs_rehash
                    else user["password"]
                )
                conn.execute(
                    "UPDATE users SET failed_attempts = 0, locked_until = NULL, password = ?, updated_at = ? WHERE id = ?",
                    (new_pw_hash, now_str, user["id"]),
                )
                raw_token = generate_token(32)
                csrf_token = generate_token(24)
                expires_str = iso_utc(now_dt + timedelta(seconds=self.settings.session_ttl_seconds))
                conn.execute(
                    """INSERT INTO sessions(token_hash, user_id, role, csrf_token, created_at, last_seen_at, expires_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (hash_session_token(raw_token), user["id"], user["role"], csrf_token, now_str, now_str, expires_str),
                )
                self._audit(
                    conn, int(user["id"]), user["role"], "auth.login_success", "user", int(user["id"]),
                    "Signed in", ip_address,
                )
                result = {
                    "ok": True,
                    "session_token": raw_token,
                    "csrf_token": csrf_token,
                    "user": {
                        "id": int(user["id"]),
                        "name": user["name"],
                        "display_name": user["display_name"] or user["name"],
                        "role": user["role"],
                        "preferred_language": user["preferred_language"],
                        "service_area": user["service_area"],
                    },
                }

        if "_error" in result:
            raise AppError(result["_error"], status_code=result["_status"], code="invalid_credentials")
        self.login_limiter.reset(f"ip:{ip_address}")
        return result

    def register(self, payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        allowed, retry_after = self.register_limiter.allow(f"reg:{ip_address}")
        if not allowed:
            raise AppError(f"Too many registration attempts. Retry in {retry_after}s.", status_code=429, code="rate_limited")

        data = require_dict(payload)
        name = clean_username(data.get("name"))
        default_display = name.split("@", 1)[0] if "@" in name else name
        raw_display = data.get("display_name")
        if not isinstance(raw_display, str) or not raw_display.strip():
            display_name = default_display[:80]
        else:
            display_name = clean_text(raw_display, 80, "display_name")
        role = clean_role(data.get("role"), allow_admin=False)
        try:
            password = validate_password_strength(data.get("password"))
        except ValueError as exc:
            raise ValidationError(str(exc), field_name="password") from exc
        area = normalize_area(data.get("service_area") or "Karachi")
        lang = clean_language(data.get("preferred_language"), default="en")
        now_str = iso_utc()

        with self.db.transaction() as conn:
            if conn.execute("SELECT 1 FROM users WHERE name = ?", (name,)).fetchone():
                raise AppError("Username is already registered.", status_code=409, code="duplicate_username")
            cur = conn.execute(
                """INSERT INTO users(name, display_name, role, password, preferred_language, service_area, is_demo, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                (name, display_name, role, hash_password(password, iterations=self.settings.pbkdf2_iterations), lang, area, now_str, now_str),
            )
            uid = int(cur.lastrowid)
            raw_token = generate_token(32)
            csrf_token = generate_token(24)
            expires_str = iso_utc(now_utc() + timedelta(seconds=self.settings.session_ttl_seconds))
            conn.execute(
                """INSERT INTO sessions(token_hash, user_id, role, csrf_token, created_at, last_seen_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (hash_session_token(raw_token), uid, role, csrf_token, now_str, now_str, expires_str),
            )
            self._audit(
                conn, uid, role, "auth.register", "user", uid,
                f"Registered as {role} in {area}", ip_address,
            )
            self._notify(
                conn, uid, "info", "Welcome to Khidmat AI",
                "Your account is active. You can now coordinate assistance safely with human oversight.",
                "overview",
            )
        return {
            "ok": True,
            "session_token": raw_token,
            "csrf_token": csrf_token,
            "user": {
                "id": uid,
                "name": name,
                "display_name": display_name,
                "role": role,
                "preferred_language": lang,
                "service_area": area,
            },
        }

    def get_session(self, raw_token: str | None) -> dict[str, Any] | None:
        if not raw_token or len(raw_token) > 256:
            return None
        thash = hash_session_token(raw_token)
        now_dt = now_utc()
        now_str = iso_utc(now_dt)
        with self.db.connect() as conn:
            row = conn.execute(
                """SELECT s.token_hash, s.user_id, s.role, s.csrf_token, s.last_seen_at, s.expires_at,
                          u.name, u.display_name, u.is_active, u.preferred_language, u.service_area
                   FROM sessions s JOIN users u ON u.id = s.user_id
                   WHERE s.token_hash = ?""",
                (thash,),
            ).fetchone()
            if not row or not int(row["is_active"]):
                return None
            exp_dt = parse_iso_datetime(row["expires_at"])
            last_dt = parse_iso_datetime(row["last_seen_at"])
            if not exp_dt or exp_dt <= now_dt:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (thash,))
                return None
            if last_dt and (now_dt - last_dt).total_seconds() > self.settings.idle_timeout_seconds:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (thash,))
                return None
            conn.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (now_str, thash))
            return {
                "token_hash": thash,
                "user_id": int(row["user_id"]),
                "name": row["name"],
                "display_name": row["display_name"] or row["name"],
                "role": row["role"],
                "csrf_token": row["csrf_token"],
                "preferred_language": row["preferred_language"],
                "service_area": row["service_area"],
            }

    def logout(self, raw_token: str | None, session: dict[str, Any] | None, ip_address: str = "") -> dict[str, Any]:
        with self.db.transaction() as conn:
            if raw_token:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(raw_token),))
            if session:
                self._audit(conn, session["user_id"], session["role"], "auth.logout", "user", session["user_id"], "Signed out", ip_address)
        return {"ok": True}

    def change_password(self, session: dict[str, Any], payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        data = require_dict(payload)
        current_pw = data.get("current_password")
        if not isinstance(current_pw, str):
            raise ValidationError("Current password is required.", field_name="current_password")
        try:
            new_pw = validate_password_strength(data.get("new_password"))
        except ValueError as exc:
            raise ValidationError(str(exc), field_name="new_password") from exc

        with self.db.transaction() as conn:
            user = conn.execute("SELECT password FROM users WHERE id = ?", (session["user_id"],)).fetchone()
            if not user:
                raise AppError("Account not found.", status_code=404)
            ok, _ = verify_password(current_pw, user["password"])
            if not ok:
                raise AppError("Current password is incorrect.", status_code=403, code="invalid_password")
            conn.execute(
                "UPDATE users SET password = ?, updated_at = ? WHERE id = ?",
                (hash_password(new_pw, iterations=self.settings.pbkdf2_iterations), iso_utc(), session["user_id"]),
            )
            # Invalidate all other sessions on password change.
            conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                (session["user_id"], session["token_hash"]),
            )
            self._audit(conn, session["user_id"], session["role"], "auth.password_changed", "user", session["user_id"], "Password rotated", ip_address)
        return {"ok": True}

    def update_profile_language(self, session: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        data = require_dict(payload)
        lang = clean_language(data.get("preferred_language"), default="en")
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE users SET preferred_language = ?, updated_at = ? WHERE id = ?",
                (lang, iso_utc(), session["user_id"]),
            )
        return {"ok": True, "preferred_language": lang}

    # ── Dashboard & Read Endpoints ────────────────────────────────────────

    def _require_role(self, session: dict[str, Any], *roles: str) -> None:
        if session["role"] not in roles:
            raise AppError("Forbidden", status_code=403, code="forbidden")

    def get_dashboard_data(self, session: dict[str, Any]) -> dict[str, Any]:
        uid = session["user_id"]
        role = session["role"]
        with self.db.transaction() as conn:
            self._refresh_expired_donations(conn)

            if role == "admin":
                requests = [
                    dict(r) for r in conn.execute(
                        "SELECT r.*, u.display_name AS owner_label FROM requests r JOIN users u ON u.id = r.owner ORDER BY r.urgency DESC, r.created_at ASC, r.id ASC"
                    ).fetchall()
                ]
                donations = [
                    dict(d) for d in conn.execute(
                        "SELECT d.*, u.display_name AS donor_label FROM donations d JOIN users u ON u.id = d.owner ORDER BY d.created_at DESC, d.id DESC"
                    ).fetchall()
                ]
                deliveries = [
                    dict(dl) for dl in conn.execute(
                        """SELECT dl.*, r.ref_code AS request_ref, r.area AS request_area, r.category, r.unit,
                                  dn.ref_code AS donation_ref, dn.area AS donation_area,
                                  v.display_name AS volunteer_name
                           FROM deliveries dl
                           JOIN requests r ON r.id = dl.request_id
                           JOIN donations dn ON dn.id = dl.donation_id
                           JOIN users v ON v.id = dl.volunteer
                           ORDER BY dl.created_at DESC, dl.id DESC"""
                    ).fetchall()
                ]
                for delivery in deliveries:
                    delivery.pop("handover_code", None)
                volunteers = [
                    dict(v) for v in conn.execute(
                        """SELECT u.id, u.name, u.display_name, u.service_area, u.is_active,
                                  SUM(CASE WHEN dl.status IN ('Assigned','Pickup Confirmed','In Transit') THEN 1 ELSE 0 END) AS active_tasks,
                                  SUM(CASE WHEN dl.status = 'Delivered' THEN 1 ELSE 0 END) AS completed_tasks
                           FROM users u LEFT JOIN deliveries dl ON dl.volunteer = u.id
                           WHERE u.role = 'volunteer'
                           GROUP BY u.id ORDER BY u.is_active DESC, u.display_name ASC"""
                    ).fetchall()
                ]
                audit = [
                    dict(a) for a in conn.execute(
                        """SELECT a.*, COALESCE(u.name, 'system') AS actor_name
                           FROM audit a LEFT JOIN users u ON u.id = a.actor
                           ORDER BY a.id DESC LIMIT 100"""
                    ).fetchall()
                ]
                users = [
                    dict(u) for u in conn.execute(
                        "SELECT id, name, display_name, role, is_active, preferred_language, service_area, is_demo, created_at FROM users ORDER BY role, id"
                    ).fetchall()
                ]
                matches = generate_recommendations(requests, donations, allow_partial=True)
                analytics = self._compute_analytics(conn)
            elif role == "beneficiary":
                requests = [
                    dict(r) for r in conn.execute(
                        """SELECT r.*, (SELECT dl.status FROM deliveries dl WHERE dl.request_id = r.id ORDER BY dl.id DESC LIMIT 1) AS latest_delivery_status,
                                  (SELECT dl.handover_code FROM deliveries dl WHERE dl.request_id = r.id AND dl.status IN ('Assigned','Pickup Confirmed','In Transit') ORDER BY dl.id DESC LIMIT 1) AS handover_code
                           FROM requests r WHERE r.owner = ? ORDER BY r.created_at DESC, r.id DESC""",
                        (uid,),
                    ).fetchall()
                ]
                donations = []
                # Privacy: beneficiary sees only anonymized delivery status tied to their own requests.
                deliveries = [
                    dict(dl) for dl in conn.execute(
                        """SELECT dl.id, dl.ref_code, dl.request_id, r.ref_code AS request_ref, dl.quantity, r.unit,
                                  r.category, dl.status, dl.handover_code, dl.pickup_confirmed_at, dl.in_transit_at, dl.delivered_at, dl.updated_at
                           FROM deliveries dl JOIN requests r ON r.id = dl.request_id
                           WHERE r.owner = ? ORDER BY dl.created_at DESC""",
                        (uid,),
                    ).fetchall()
                ]
                volunteers, audit, users, matches, analytics = [], [], [], [], None
            elif role == "donor":
                requests = []
                donations = [
                    dict(d) for d in conn.execute(
                        "SELECT * FROM donations WHERE owner = ? ORDER BY created_at DESC, id DESC",
                        (uid,),
                    ).fetchall()
                ]
                # Privacy: donor NEVER receives beneficiary ID, name, description, or address.
                deliveries = [
                    dict(dl) for dl in conn.execute(
                        """SELECT dl.id, dl.ref_code, dl.donation_id, dn.ref_code AS donation_ref,
                                  r.category, r.area AS general_area, dl.quantity, r.unit,
                                  dl.status, dl.delivered_at, dl.updated_at
                           FROM deliveries dl
                           JOIN donations dn ON dn.id = dl.donation_id
                           JOIN requests r ON r.id = dl.request_id
                           WHERE dn.owner = ? ORDER BY dl.created_at DESC""",
                        (uid,),
                    ).fetchall()
                ]
                volunteers, audit, users, matches, analytics = [], [], [], [], self._compute_donor_impact(conn, uid)
            else:  # volunteer
                requests = []
                donations = []
                # Privacy: volunteer sees only operational pickup/delivery info for their assigned tasks.
                deliveries = [
                    dict(dl) for dl in conn.execute(
                        """SELECT dl.id, dl.ref_code, dl.request_id, dl.donation_id, r.ref_code AS request_ref,
                                  dn.ref_code AS donation_ref, r.category, r.unit,
                                  dn.area AS pickup_area, dn.pickup_window, dn.handling_notes,
                                  r.area AS dropoff_area, dl.quantity, dn.expires_at,
                                  dl.pickup_instructions, dl.status, dl.pickup_confirmed_at,
                                  dl.in_transit_at, dl.delivered_at, dl.issue_note, dl.resolution_note,
                                  dl.created_at, dl.updated_at
                           FROM deliveries dl
                           JOIN requests r ON r.id = dl.request_id
                           JOIN donations dn ON dn.id = dl.donation_id
                           WHERE dl.volunteer = ?
                           ORDER BY CASE dl.status WHEN 'In Transit' THEN 1 WHEN 'Pickup Confirmed' THEN 2 WHEN 'Assigned' THEN 3 WHEN 'Failed' THEN 4 ELSE 5 END, dl.updated_at DESC""",
                        (uid,),
                    ).fetchall()
                ]
                volunteers, audit, users, matches, analytics = [], [], [], [], self._compute_volunteer_impact(conn, uid)

            notifications = [
                dict(n) for n in conn.execute(
                    "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 30",
                    (uid,),
                ).fetchall()
            ]
            unread_count = conn.execute(
                "SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND is_read = 0",
                (uid,),
            ).fetchone()["n"]

            has_demo_data = bool(
                conn.execute("SELECT 1 FROM requests WHERE is_demo = 1 LIMIT 1").fetchone()
                or conn.execute("SELECT 1 FROM donations WHERE is_demo = 1 LIMIT 1").fetchone()
            )

        return {
            "role": role,
            "user": {
                "id": uid,
                "name": session["name"],
                "display_name": session["display_name"],
                "role": role,
                "preferred_language": session["preferred_language"],
                "service_area": session["service_area"],
            },
            "csrf_token": session["csrf_token"],
            "has_demo_data": has_demo_data,
            "gemini_configured": self.settings.gemini_configured,
            "requests": requests,
            "donations": donations,
            "deliveries": deliveries,
            "volunteers": volunteers,
            "audit": audit,
            "users": users,
            "matches": matches,
            "analytics": analytics,
            "notifications": notifications,
            "unread_notifications": int(unread_count),
        }

    # ── Requests (Beneficiary + Admin Review) ─────────────────────────────

    def create_request(self, session: dict[str, Any], payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "beneficiary")
        data = require_dict(payload)

        desc = clean_text(data.get("description"), 1000, "description", min_len=3, allow_newlines=True)
        area = normalize_area(data.get("area"))
        quantity = clean_int(data.get("quantity"), "quantity", minimum=1, maximum=10_000)
        urgency = clean_int(data.get("urgency", 1), "urgency", minimum=1, maximum=3)
        category = clean_category(data.get("category"), default="cooked_meals")
        unit = clean_unit(data.get("unit"), default="meals" if category == "cooked_meals" else "packs")
        household_size = clean_int(data.get("household_size", 4), "household_size", minimum=1, maximum=50)
        language = clean_language(data.get("language"), default=session.get("preferred_language", "en"))
        context_note = clean_text(data.get("context_note"), 400, "context_note", required=False, allow_newlines=True)
        ai_consent = clean_bool(data.get("ai_consent"), "ai_consent", default=False)
        ai_summary = clean_text(data.get("ai_summary"), 500, "ai_summary", required=False)
        ai_source = clean_text(data.get("ai_source"), 40, "ai_source", required=False)

        if not ai_consent:
            ai_summary = ai_source = ""
        now_str = iso_utc()
        with self.db.transaction() as conn:
            open_rows = [
                dict(r) for r in conn.execute(
                    "SELECT id, ref_code, owner, description, area, category, status FROM requests WHERE status NOT IN ('Delivered', 'Rejected', 'Withdrawn')"
                ).fetchall()
            ]
            # Exact duplicate block for same owner, same area, same text.
            cand_norm = " ".join(desc.casefold().split())
            for r in open_rows:
                if int(r["owner"]) == session["user_id"] and r["area"].casefold() == area.casefold():
                    if " ".join(r["description"].casefold().split()) == cand_norm:
                        raise AppError(
                            f"Possible duplicate request ({r['ref_code']}). Track your existing request instead of resubmitting.",
                            status_code=400,
                            code="duplicate_request",
                        )

            dupes = detect_potential_duplicates(desc, area, category, open_rows, owner_id=session["user_id"], threshold=0.6)
            duplicate_of = dupes[0]["request_id"] if (dupes and dupes[0]["same_owner"] and dupes[0]["similarity"] >= 0.72) else None

            ref_code = _next_ref(conn, "requests", "REQ")
            cur = conn.execute(
                """INSERT INTO requests(
                       ref_code, owner, description, category, unit, area, quantity, quantity_allocated,
                       household_size, urgency, language, status, ai_consent, ai_summary, ai_source,
                       duplicate_of, context_note, is_demo, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 'Pending', ?, ?, ?, ?, ?, 0, ?, ?)""",
                (
                    ref_code, session["user_id"], desc, category, unit, area, quantity,
                    household_size, urgency, language, int(ai_consent),
                    ai_summary or None, ai_source or None, duplicate_of, context_note, now_str, now_str,
                ),
            )
            req_id = int(cur.lastrowid)
            detail = f"{ref_code}: {quantity} {unit} ({category}) in {area}, urgency={urgency}"
            if duplicate_of:
                detail += f" [flagged possible duplicate of request #{duplicate_of}]"
            self._audit(conn, session["user_id"], session["role"], "request.created", "request", req_id, detail, ip_address)
            self._notify_admins(
                conn, "alert" if urgency == 3 else "info",
                f"New {URGENCY_LABELS[urgency]} request {ref_code}",
                f"{CATEGORY_LABELS[category]} ({quantity} {unit}) requested in {area}."
                + (" Flagged for duplicate review." if duplicate_of else ""),
                "requests",
            )
        return {"ok": True, "id": req_id, "ref_code": ref_code, "duplicate_warning": bool(duplicate_of), "potential_duplicates": dupes}

    def update_beneficiary_request(self, session: dict[str, Any], req_id: int, payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "beneficiary")
        data = require_dict(payload)
        action = clean_enum(data.get("action", "edit"), ("edit", "withdraw"), "action")
        now_str = iso_utc()

        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM requests WHERE id = ?", (req_id,)).fetchone()
            if not row or int(row["owner"]) != session["user_id"]:
                raise AppError("Request not found.", status_code=404, code="not_found")
            if row["status"] not in ("Pending", "Needs Info"):
                raise AppError("Only Pending or Needs Info requests can be modified.", status_code=409, code="invalid_state")

            if action == "withdraw":
                conn.execute(
                    "UPDATE requests SET status = 'Withdrawn', updated_at = ? WHERE id = ?",
                    (now_str, req_id),
                )
                self._audit(conn, session["user_id"], session["role"], "request.withdrawn", "request", req_id, f"{row['ref_code']} withdrawn by beneficiary", ip_address)
                return {"ok": True, "status": "Withdrawn"}

            desc = clean_text(data.get("description", row["description"]), 1000, "description", min_len=3, allow_newlines=True)
            area = normalize_area(data.get("area", row["area"]))
            quantity = clean_int(data.get("quantity", row["quantity"]), "quantity", minimum=1, maximum=10_000)
            urgency = clean_int(data.get("urgency", row["urgency"]), "urgency", minimum=1, maximum=3)
            household_size = clean_int(data.get("household_size", row["household_size"]), "household_size", minimum=1, maximum=50)
            context_note = clean_text(data.get("context_note", row["context_note"]), 400, "context_note", required=False, allow_newlines=True)
            next_status = "Pending" if row["status"] == "Needs Info" else row["status"]

            conn.execute(
                """UPDATE requests SET description = ?, area = ?, quantity = ?, urgency = ?,
                       household_size = ?, context_note = ?, status = ?, ai_consent = 0, ai_summary = NULL, ai_source = NULL, updated_at = ?
                   WHERE id = ?""",
                (desc, area, quantity, urgency, household_size, context_note, next_status, now_str, req_id),
            )
            self._audit(conn, session["user_id"], session["role"], "request.updated", "request", req_id, f"{row['ref_code']} updated", ip_address)
        return {"ok": True, "status": next_status}

    def review_request(self, session: dict[str, Any], req_id: int, payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "admin")
        data = require_dict(payload)
        decision = clean_enum(data.get("decision"), ("Approved", "Rejected", "Needs Info", "Pending"), "decision")
        reason = clean_text(data.get("reason"), 400, "reason", min_len=4)
        clear_dup = clean_bool(data.get("clear_duplicate"), "clear_duplicate", default=False)
        now_str = iso_utc()

        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM requests WHERE id = ?", (req_id,)).fetchone()
            if not row:
                raise AppError("Request not found.", status_code=404)
            if row["status"] in ("Assigned", "Pickup Confirmed", "In Transit", "Delivered", "Withdrawn"):
                raise AppError(f"Cannot review a request in '{row['status']}' state.", status_code=409, code="invalid_state")

            dup_val = None if clear_dup else row["duplicate_of"]
            conn.execute(
                """UPDATE requests SET status = ?, review_reason = ?, reviewed_by = ?, reviewed_at = ?,
                       duplicate_of = ?, updated_at = ? WHERE id = ?""",
                (decision, reason, session["user_id"], now_str, dup_val, now_str, req_id),
            )
            self._audit(
                conn, session["user_id"], session["role"], f"request.review_{decision.lower().replace(' ', '_')}",
                "request", req_id, f"{row['ref_code']}: {reason}", ip_address,
            )
            self._notify(
                conn, int(row["owner"]), "status",
                f"Request {row['ref_code']}: {decision}",
                reason, "requests",
            )
        return {"ok": True, "status": decision}

    # ── Donations (Donor) ─────────────────────────────────────────────────

    def create_donation(self, session: dict[str, Any], payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "donor")
        data = require_dict(payload)

        desc = clean_text(data.get("description"), 1000, "description", min_len=3, allow_newlines=True)
        area = normalize_area(data.get("area"))
        quantity = clean_int(data.get("quantity"), "quantity", minimum=1, maximum=10_000)
        category = clean_category(data.get("category"), default="cooked_meals")
        unit = clean_unit(data.get("unit"), default="meals" if category == "cooked_meals" else "packs")
        pickup_window = clean_text(data.get("pickup_window"), 120, "pickup_window", required=False)
        handling_notes = clean_text(data.get("handling_notes"), 300, "handling_notes", required=False, allow_newlines=True)
        if self.settings.is_production and category in ("cooked_meals", "baby_nutrition") and not data.get("expires_at"):
            raise ValidationError("Please specify when perishable items expire.", field_name="expires_at")
        prepared_at, expires_at = validate_food_safety(
            category, data.get("prepared_at"), data.get("expires_at"), require_future_expiry=True
        )
        now_str = iso_utc()

        with self.db.transaction() as conn:
            ref_code = _next_ref(conn, "donations", "DON")
            cur = conn.execute(
                """INSERT INTO donations(
                       ref_code, owner, description, category, unit, area, quantity, quantity_initial,
                       prepared_at, expires_at, pickup_window, handling_notes, status, is_demo, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Available', 0, ?, ?)""",
                (
                    ref_code, session["user_id"], desc, category, unit, area, quantity, quantity,
                    prepared_at, expires_at, pickup_window, handling_notes, now_str, now_str,
                ),
            )
            don_id = int(cur.lastrowid)
            self._audit(
                conn, session["user_id"], session["role"], "donation.created", "donation", don_id,
                f"{ref_code}: {quantity} {unit} ({category}) in {area}", ip_address,
            )
            self._notify_admins(
                conn, "info", f"New donation {ref_code}",
                f"{quantity} {unit} of {CATEGORY_LABELS[category]} offered in {area}.", "donations",
            )
        return {"ok": True, "id": don_id, "ref_code": ref_code}

    def withdraw_donation(self, session: dict[str, Any], don_id: int, ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "donor", "admin")
        now_str = iso_utc()
        with self.db.transaction() as conn:
            row = conn.execute("SELECT * FROM donations WHERE id = ?", (don_id,)).fetchone()
            if not row or (session["role"] == "donor" and int(row["owner"]) != session["user_id"]):
                raise AppError("Donation not found.", status_code=404)
            if row["status"] in ("Withdrawn", "Allocated"):
                raise AppError(f"Donation cannot be withdrawn from '{row['status']}' state.", status_code=409)
            conn.execute(
                "UPDATE donations SET status = 'Withdrawn', quantity = 0, updated_at = ? WHERE id = ?",
                (now_str, don_id),
            )
            self._audit(conn, session["user_id"], session["role"], "donation.withdrawn", "donation", don_id, f"{row['ref_code']} withdrawn", ip_address)
        return {"ok": True, "status": "Withdrawn"}

    # ── Allocation Engine & Human Approval ────────────────────────────────

    def get_matches(self, session: dict[str, Any]) -> list[dict[str, Any]]:
        self._require_role(session, "admin")
        with self.db.transaction() as conn:
            self._refresh_expired_donations(conn)
            reqs = [
                dict(r) for r in conn.execute(
                    "SELECT * FROM requests WHERE status IN ('Pending', 'Approved', 'Partially Allocated')"
                ).fetchall()
            ]
            dons = [
                dict(d) for d in conn.execute(
                    "SELECT * FROM donations WHERE status IN ('Available', 'Partially Allocated') AND quantity > 0"
                ).fetchall()
            ]
        return generate_recommendations(reqs, dons, allow_partial=True)

    def allocate(self, session: dict[str, Any], payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "admin")
        data = require_dict(payload)

        req_id = clean_int(data.get("request"), "request", minimum=1, maximum=10_000_000)
        don_id = clean_int(data.get("donation"), "donation", minimum=1, maximum=10_000_000)
        vol_id = clean_int(data.get("volunteer"), "volunteer", minimum=1, maximum=10_000_000)
        approval_reason = clean_text(
            data.get("reason") or "Verified need, stock safety, and dispatch feasibility.",
            400, "reason", min_len=3,
        )
        pickup_instructions = clean_text(
            data.get("pickup_instructions") or "Verify packaging integrity and confirm handover code on delivery.",
            300, "pickup_instructions", required=False,
        )
        idem_key = clean_text(data.get("idempotency_key"), 80, "idempotency_key", required=False) or None
        requested_qty_raw = data.get("quantity")
        now_str = iso_utc()

        with self.db.transaction() as conn:
            self._refresh_expired_donations(conn)

            if idem_key:
                existing_alloc = conn.execute(
                    "SELECT id FROM allocations WHERE idempotency_key = ?", (idem_key,)
                ).fetchone()
                if existing_alloc:
                    raise AppError("Duplicate allocation submission ignored (idempotency key already used).", status_code=409, code="duplicate_allocation")

            req = conn.execute("SELECT * FROM requests WHERE id = ?", (req_id,)).fetchone()
            don = conn.execute("SELECT * FROM donations WHERE id = ?", (don_id,)).fetchone()
            vol = conn.execute("SELECT id, display_name FROM users WHERE id = ? AND role = 'volunteer' AND is_active = 1", (vol_id,)).fetchone()

            if not req or req["status"] not in ("Pending", "Approved", "Partially Allocated"):
                raise AppError("Request is not eligible for allocation.", status_code=400, code="invalid_allocation")
            if not don or don["status"] not in ("Available", "Partially Allocated"):
                raise AppError("Donation is not available for allocation.", status_code=400, code="invalid_allocation")
            if is_expired(don["expires_at"]):
                conn.execute("UPDATE donations SET status = 'Expired', updated_at = ? WHERE id = ?", (now_str, don_id))
                raise AppError("Cannot allocate an expired donation (food safety block).", status_code=400, code="expired_donation")
            if not vol:
                raise AppError("Selected volunteer is invalid or inactive.", status_code=400, code="invalid_volunteer")
            if req["category"] != don["category"]:
                raise AppError(
                    f"Incompatible resource categories ({req['category']} vs {don['category']}).",
                    status_code=400, code="category_mismatch",
                )

            remaining_need = int(req["quantity"]) - int(req["quantity_allocated"])
            if remaining_need <= 0:
                raise AppError("Request is already fully allocated.", status_code=409, code="already_allocated")

            avail_stock = int(don["quantity"])
            if avail_stock <= 0:
                raise AppError("Selected donation has no remaining stock.", status_code=400, code="insufficient_stock")

            if requested_qty_raw is not None and str(requested_qty_raw).strip() != "":
                alloc_qty = clean_int(requested_qty_raw, "quantity", minimum=1, maximum=10_000)
                if alloc_qty > remaining_need:
                    raise AppError(f"Quantity exceeds remaining request need ({remaining_need}).", status_code=400, code="over_allocation")
                if alloc_qty > avail_stock:
                    raise AppError(f"Quantity exceeds available donation stock ({avail_stock}).", status_code=400, code="insufficient_stock")
            else:
                alloc_qty = min(remaining_need, avail_stock)

            score_info = score_match_pair(dict(req), dict(don), avail_stock) or {"score": 0.0, "factors": {}, "reason": approval_reason}
            new_don_qty = avail_stock - alloc_qty
            new_don_status = "Allocated" if new_don_qty == 0 else "Partially Allocated"
            new_req_alloc = int(req["quantity_allocated"]) + alloc_qty
            new_req_status = "Assigned" if new_req_alloc >= int(req["quantity"]) else "Partially Allocated"

            # Atomic conditional updates guaranteeing zero negative stock even under concurrency.
            cur_upd = conn.execute(
                "UPDATE donations SET quantity = quantity - ?, status = ?, updated_at = ? WHERE id = ? AND quantity >= ?",
                (alloc_qty, new_don_status, now_str, don_id, alloc_qty),
            )
            if cur_upd.rowcount != 1:
                raise AppError("Concurrent stock update conflict. Refresh and retry.", status_code=409, code="stock_conflict")

            conn.execute(
                """UPDATE requests SET quantity_allocated = ?, status = ?,
                       review_reason = COALESCE(review_reason, ?),
                       reviewed_by = COALESCE(reviewed_by, ?),
                       reviewed_at = COALESCE(reviewed_at, ?),
                       updated_at = ?
                   WHERE id = ?""",
                (new_req_alloc, new_req_status, approval_reason, session["user_id"], now_str, now_str, req_id),
            )

            cur_alloc = conn.execute(
                """INSERT INTO allocations(
                       request_id, donation_id, allocated_quantity, score, explanation_json,
                       approval_reason, approved_by, idempotency_key, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    req_id, don_id, alloc_qty, score_info["score"],
                    json.dumps(score_info["factors"]), approval_reason, session["user_id"], idem_key, now_str,
                ),
            )
            alloc_id = int(cur_alloc.lastrowid)
            del_ref = _next_ref(conn, "deliveries", "DEL")
            handover_code = generate_handover_code()

            cur_del = conn.execute(
                """INSERT INTO deliveries(
                       ref_code, allocation_id, request_id, donation_id, volunteer, quantity,
                       handover_code, pickup_instructions, status, is_demo, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Assigned', 0, ?, ?)""",
                (del_ref, alloc_id, req_id, don_id, vol_id, alloc_qty, handover_code, pickup_instructions, now_str, now_str),
            )
            del_id = int(cur_del.lastrowid)

            self._audit(
                conn, session["user_id"], session["role"], "allocation.approved", "delivery", del_id,
                f"{del_ref}: {alloc_qty} {req['unit']} from {don['ref_code']} to {req['ref_code']} (score {score_info['score']}); {approval_reason}",
                ip_address,
            )
            self._notify(
                conn, int(req["owner"]), "status",
                f"Support assigned for {req['ref_code']}",
                f"{alloc_qty} {req['unit']} allocated. Handover code: {handover_code}.",
                "requests",
            )
            self._notify(
                conn, int(don["owner"]), "impact",
                f"Donation {don['ref_code']} allocated",
                f"{alloc_qty} {don['unit']} assigned to a verified request in {req['area']} (identity protected).",
                "donations",
            )
            self._notify(
                conn, vol_id, "task",
                f"New pickup assigned: {del_ref}",
                f"Collect {alloc_qty} {req['unit']} from {don['area']} for dispatch to {req['area']}.",
                "tasks",
            )
        return {
            "ok": True,
            "allocation_id": alloc_id,
            "delivery_id": del_id,
            "delivery_ref": del_ref,
            "allocated_quantity": alloc_qty,
            "request_status": new_req_status,
            "donation_remaining": new_don_qty,
        }

    # ── Volunteer Delivery State Machine & Exceptions ─────────────────────

    def _transition_delivery(
        self,
        session: dict[str, Any],
        delivery_id: int,
        target_status: str,
        handover_code: str = "",
        note: str = "",
        ip_address: str = "",
    ) -> dict[str, Any]:
        self._require_role(session, "volunteer")
        now_str = iso_utc()
        with self.db.transaction() as conn:
            dl = conn.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
            if not dl or int(dl["volunteer"]) != session["user_id"]:
                raise AppError("Delivery assignment not found.", status_code=404, code="not_found")
            current = dl["status"]
            if target_status not in DELIVERY_TRANSITIONS.get(current, set()):
                raise AppError(
                    f"Cannot change delivery status from '{current}' to '{target_status}'.",
                    status_code=400, code="invalid_transition",
                )

            if target_status != "Failed":
                stock = conn.execute("SELECT expires_at FROM donations WHERE id = ?", (dl["donation_id"],)).fetchone()
                if not stock or is_expired(stock["expires_at"]):
                    raise AppError("This donation has expired. Stop and report an issue.", status_code=409)
            if target_status == "Delivered":
                supplied = str(handover_code).strip().upper()
                if supplied.isdigit():
                    supplied = "KH-" + supplied
                if not supplied or supplied != dl["handover_code"]:
                    raise AppError("Ask the recipient for the correct handover code.", status_code=400, code="invalid_handover")

            ts_col = {
                "Pickup Confirmed": "pickup_confirmed_at",
                "In Transit": "in_transit_at",
                "Delivered": "delivered_at",
            }.get(target_status)

            if ts_col:
                conn.execute(
                    f"UPDATE deliveries SET status = ?, {ts_col} = ?, updated_at = ? WHERE id = ?",
                    (target_status, now_str, now_str, delivery_id),
                )
            else:
                conn.execute(
                    "UPDATE deliveries SET status = ?, issue_note = ?, updated_at = ? WHERE id = ?",
                    (target_status, note[:400], now_str, delivery_id),
                )

            req = conn.execute("SELECT * FROM requests WHERE id = ?", (dl["request_id"],)).fetchone()
            don = conn.execute("SELECT * FROM donations WHERE id = ?", (dl["donation_id"],)).fetchone()

            if req:
                # Only promote request status cleanly when full quantity is assigned/active.
                if target_status == "Delivered":
                    undelivered = conn.execute(
                        "SELECT COUNT(*) AS n FROM deliveries WHERE request_id = ? AND status NOT IN ('Delivered', 'Cancelled')",
                        (req["id"],),
                    ).fetchone()["n"]
                    new_req_status = "Delivered" if (int(req["quantity_allocated"]) >= int(req["quantity"]) and undelivered == 0) else "Partially Allocated"
                elif target_status == "Failed":
                    new_req_status = "Exception"
                elif int(req["quantity_allocated"]) >= int(req["quantity"]):
                    new_req_status = target_status
                else:
                    new_req_status = "Partially Allocated"
                conn.execute(
                    "UPDATE requests SET status = ?, updated_at = ? WHERE id = ?",
                    (new_req_status, now_str, req["id"]),
                )

            event = f"delivery.{target_status.lower().replace(' ', '_')}"
            self._audit(
                conn, session["user_id"], session["role"], event, "delivery", delivery_id,
                f"{dl['ref_code']}: {current} to {target_status}" + (f" | {note}" if note else ""),
                ip_address,
            )

            if target_status == "Delivered" and req and don:
                self._notify(conn, int(req["owner"]), "status", f"Delivered: {req['ref_code']}", "Your assistance delivery has been marked complete.", "requests")
                self._notify(conn, int(don["owner"]), "impact", f"Impact confirmed: {don['ref_code']}", f"{dl['quantity']} {req['unit']} delivered successfully in {req['area']}.", "donations")
                self._notify_admins(conn, "success", f"Delivery completed: {dl['ref_code']}", f"{dl['quantity']} {req['unit']} delivered to {req['area']}.", "deliveries")
            elif target_status == "Failed" and req:
                self._notify_admins(conn, "alert", f"Delivery exception: {dl['ref_code']}", f"Issue reported: {note or 'Volunteer reported delivery failure'}", "deliveries")
            elif req and target_status in ("Pickup Confirmed", "In Transit"):
                self._notify(conn, int(req["owner"]), "status", f"{req['ref_code']}: {target_status}", f"Delivery {dl['ref_code']} status updated.", "requests")

        return {"ok": True, "status": target_status, "delivery_ref": dl["ref_code"]}

    def confirm_pickup(self, session: dict[str, Any], delivery_id: int, ip_address: str = "") -> dict[str, Any]:
        return self._transition_delivery(session, delivery_id, "Pickup Confirmed", ip_address=ip_address)

    def start_transit(self, session: dict[str, Any], delivery_id: int, ip_address: str = "") -> dict[str, Any]:
        return self._transition_delivery(session, delivery_id, "In Transit", ip_address=ip_address)

    def complete_delivery(self, session: dict[str, Any], delivery_id: int, ip_address: str = "", handover_code: str = "") -> dict[str, Any]:
        return self._transition_delivery(session, delivery_id, "Delivered", ip_address=ip_address, handover_code=handover_code)

    def report_delivery_issue(self, session: dict[str, Any], delivery_id: int, payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        data = require_dict(payload)
        note = clean_text(data.get("note"), 400, "note", min_len=5)
        return self._transition_delivery(session, delivery_id, "Failed", note=note, ip_address=ip_address)

    def resolve_delivery(self, session: dict[str, Any], delivery_id: int, payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        """Admin reassigns volunteer or cancels delivery (with explicit safe restock choice)."""
        self._require_role(session, "admin")
        data = require_dict(payload)
        action = clean_enum(data.get("action"), ("reassign", "cancel"), "action")
        note = clean_text(data.get("note"), 400, "note", min_len=4)
        restock = clean_bool(data.get("restock"), "restock", default=False)
        now_str = iso_utc()

        with self.db.transaction() as conn:
            dl = conn.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
            if not dl:
                raise AppError("Delivery not found.", status_code=404)
            if dl["status"] in ("Delivered", "Cancelled"):
                raise AppError(f"Delivery is already finalized ({dl['status']}).", status_code=409)

            req = conn.execute("SELECT * FROM requests WHERE id = ?", (dl["request_id"],)).fetchone()
            don = conn.execute("SELECT * FROM donations WHERE id = ?", (dl["donation_id"],)).fetchone()

            if action == "reassign":
                vol_id = clean_int(data.get("volunteer"), "volunteer", minimum=1, maximum=10_000_000)
                vol = conn.execute("SELECT id, display_name FROM users WHERE id = ? AND role = 'volunteer' AND is_active = 1", (vol_id,)).fetchone()
                if not vol:
                    raise AppError("Target volunteer not found or inactive.", status_code=400)
                conn.execute(
                    """UPDATE deliveries SET volunteer = ?, status = 'Assigned', resolution_note = ?, updated_at = ?
                       WHERE id = ?""",
                    (vol_id, note, now_str, delivery_id),
                )
                if req:
                    conn.execute("UPDATE requests SET status = 'Assigned', updated_at = ? WHERE id = ?", (now_str, req["id"]))
                self._audit(conn, session["user_id"], session["role"], "delivery.reassigned", "delivery", delivery_id, f"{dl['ref_code']} reassigned to volunteer #{vol_id}: {note}", ip_address)
                self._notify(conn, vol_id, "task", f"Reassigned delivery: {dl['ref_code']}", f"Updated task note: {note}", "tasks")
                return {"ok": True, "status": "Assigned"}

            # Cancel flow: optionally restock ONLY if safe and not expired.
            conn.execute(
                "UPDATE deliveries SET status = 'Cancelled', resolution_note = ?, updated_at = ? WHERE id = ?",
                (note, now_str, delivery_id),
            )
            restocked = False
            if restock and don and not is_expired(don["expires_at"]) and don["status"] != "Withdrawn":
                new_qty = int(don["quantity"]) + int(dl["quantity"])
                new_status = "Available" if new_qty >= int(don["quantity_initial"]) else "Partially Allocated"
                conn.execute(
                    "UPDATE donations SET quantity = ?, status = ?, updated_at = ? WHERE id = ?",
                    (new_qty, new_status, now_str, don["id"]),
                )
                restocked = True
            if req:
                new_alloc = max(0, int(req["quantity_allocated"]) - int(dl["quantity"]))
                new_req_status = "Approved" if new_alloc == 0 else "Partially Allocated"
                conn.execute(
                    "UPDATE requests SET quantity_allocated = ?, status = ?, updated_at = ? WHERE id = ?",
                    (new_alloc, new_req_status, now_str, req["id"]),
                )
                self._notify(conn, int(req["owner"]), "status", f"Delivery rescheduled: {dl['ref_code']}", f"Request returned to active queue. Reason: {note}", "requests")
            self._audit(
                conn, session["user_id"], session["role"], "delivery.cancelled", "delivery", delivery_id,
                f"{dl['ref_code']} cancelled (restocked={restocked}): {note}", ip_address,
            )
            return {"ok": True, "status": "Cancelled", "restocked": restocked}

    # ── AI Multilingual Triage ────────────────────────────────────────────

    def analyze_request_ai(self, session: dict[str, Any], payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "beneficiary", "admin")
        allowed, retry_after = self.ai_limiter.allow(f"ai:{session['user_id']}")
        if not allowed:
            raise AppError(f"AI assist rate limit reached. Retry in {retry_after}s.", status_code=429, code="rate_limited")

        data = require_dict(payload)
        if data.get("consent") is not True:
            raise ValidationError("Explicit consent is required before analyzing request text.", field_name="consent")
        desc = clean_text(data.get("description"), 1000, "description", min_len=3, allow_newlines=True)
        area_hint = clean_text(data.get("area"), 100, "area", required=False)
        cat_hint = clean_text(data.get("category"), 40, "category", required=False)

        with self.db.connect() as conn:
            if session["role"] == "admin":
                request_id = clean_int(data.get("request_id"), "request_id", maximum=10_000_000)
                record = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
                if not record or not record["ai_consent"] or record["status"] == "Withdrawn":
                    raise AppError("The household did not authorize this summary.", status_code=403)
                desc, area_hint, cat_hint = record["description"], record["area"], record["category"]
            open_reqs = [
                dict(r) for r in conn.execute(
                    "SELECT id, ref_code, owner, description, area, category, status FROM requests WHERE status NOT IN ('Delivered', 'Rejected', 'Withdrawn')"
                ).fetchall()
            ]
        # Privacy: beneficiaries only see duplicate flags against their own open requests, never others'.
        scoped_reqs = open_reqs if session["role"] == "admin" else [r for r in open_reqs if int(r["owner"]) == session["user_id"]]

        result = analyze_welfare_request(
            desc,
            self.settings,
            area_hint=area_hint,
            category_hint=cat_hint,
            existing_requests=scoped_reqs,
            owner_id=session["user_id"] if session["role"] == "beneficiary" else None,
        )
        # Backward-compat top-level `summary` key alongside structured fields.
        result["summary"] = result["english_summary"]

        with self.db.transaction() as conn:
            self._audit(
                conn, session["user_id"], session["role"], "ai.analyze", "ai", None,
                f"source={result['source']}, lang={result['language_detected']}, pii_redacted={','.join(result['pii_redacted']) or 'none'}",
                ip_address,
            )
        return result

    # ── Admin User Management, Notifications, Analytics, Export ───────────

    def create_user(self, session: dict[str, Any], payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "admin")
        data = require_dict(payload)
        name = clean_username(data.get("name"))
        default_display = name.split("@", 1)[0] if "@" in name else name
        raw_display = data.get("display_name")
        if not isinstance(raw_display, str) or not raw_display.strip():
            display_name = default_display[:80]
        else:
            display_name = clean_text(raw_display, 80, "display_name")
        role = clean_role(data.get("role"), allow_admin=True)
        try:
            password = validate_password_strength(data.get("password"))
        except ValueError as exc:
            raise ValidationError(str(exc), field_name="password") from exc
        area = normalize_area(data.get("service_area") or "Karachi")
        lang = clean_language(data.get("preferred_language"), default="en")
        now_str = iso_utc()

        with self.db.transaction() as conn:
            if conn.execute("SELECT 1 FROM users WHERE name = ?", (name,)).fetchone():
                raise AppError("Username already exists.", status_code=409)
            cur = conn.execute(
                """INSERT INTO users(name, display_name, role, password, preferred_language, service_area, is_demo, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                (name, display_name, role, hash_password(password, iterations=self.settings.pbkdf2_iterations), lang, area, now_str, now_str),
            )
            uid = int(cur.lastrowid)
            self._audit(conn, session["user_id"], session["role"], "user.created", "user", uid, f"Created {name} ({role})", ip_address)
        return {"ok": True, "id": uid, "name": name, "role": role}

    def set_user_active(self, session: dict[str, Any], user_id: int, payload: dict[str, Any], ip_address: str = "") -> dict[str, Any]:
        self._require_role(session, "admin")
        data = require_dict(payload)
        is_active = clean_bool(data.get("is_active"), "is_active")
        if user_id == session["user_id"] and not is_active:
            raise AppError("You cannot deactivate your own admin account.", status_code=400)
        with self.db.transaction() as conn:
            row = conn.execute("SELECT name, role FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                raise AppError("User not found.", status_code=404)
            conn.execute("UPDATE users SET is_active = ?, updated_at = ? WHERE id = ?", (int(is_active), iso_utc(), user_id))
            if not is_active:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            self._audit(
                conn, session["user_id"], session["role"],
                "user.activated" if is_active else "user.deactivated",
                "user", user_id, f"{row['name']} ({row['role']})", ip_address,
            )
        return {"ok": True, "is_active": is_active}

    def mark_notifications_read(self, session: dict[str, Any], payload: dict[str, Any] | None = None) -> dict[str, Any]:
        with self.db.transaction() as conn:
            conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (session["user_id"],))
        return {"ok": True}

    def _compute_analytics(self, conn: sqlite3.Connection) -> dict[str, Any]:
        reqs = [dict(r) for r in conn.execute("SELECT * FROM requests").fetchall()]
        dons = [dict(d) for d in conn.execute("SELECT * FROM donations").fetchall()]
        dels = [dict(d) for d in conn.execute("SELECT * FROM deliveries").fetchall()]
        active_vols = conn.execute("SELECT COUNT(*) AS n FROM users WHERE role='volunteer' AND is_active=1").fetchone()["n"]

        total_requests = len(reqs)
        pending_requests = sum(1 for r in reqs if r["status"] in ("Pending", "Needs Info"))
        approved_requests = sum(1 for r in reqs if r["status"] in ("Approved", "Partially Allocated"))
        fulfilled_requests = sum(1 for r in reqs if r["status"] == "Delivered")
        in_progress_deliveries = sum(1 for d in dels if d["status"] in ("Pickup Confirmed", "In Transit"))
        pending_pickups = sum(1 for d in dels if d["status"] == "Assigned")
        completed_deliveries = sum(1 for d in dels if d["status"] == "Delivered")
        failed_deliveries = sum(1 for d in dels if d["status"] == "Failed")

        total_initial_stock = sum(int(d["quantity_initial"]) for d in dons)
        available_stock = sum(int(d["quantity"]) for d in dons if d["status"] in ("Available", "Partially Allocated"))
        expired_batches = sum(1 for d in dons if d["status"] == "Expired")
        allocated_stock = sum(int(d["quantity"]) for d in dels if d["status"] != "Cancelled")

        utilization_rate = round((allocated_stock / total_initial_stock) * 100, 1) if total_initial_stock > 0 else 0.0
        active_req_denom = sum(1 for r in reqs if r["status"] not in ("Rejected", "Withdrawn"))
        fulfillment_rate = round((fulfilled_requests / active_req_denom) * 100, 1) if active_req_denom > 0 else 0.0

        # Average waiting time (hours) across open requests derived strictly from timestamps.
        now_dt = now_utc()
        wait_hours = []
        for r in reqs:
            if r["status"] in ("Pending", "Needs Info", "Approved", "Partially Allocated"):
                cdt = parse_iso_datetime(r["created_at"])
                if cdt:
                    wait_hours.append(max(0.0, (now_dt - cdt).total_seconds() / 3600.0))
        avg_wait_hours = round(sum(wait_hours) / len(wait_hours), 1) if wait_hours else 0.0

        # Perishable units allocated/delivered (measured directly from DB — labeled accurately).
        perishable_don_ids = {int(d["id"]) for d in dons if d["category"] in PERISHABLE_CATEGORIES}
        perishable_rescued = sum(
            int(d["quantity"]) for d in dels
            if int(d["donation_id"]) in perishable_don_ids and d["status"] in ("Delivered", "In Transit", "Pickup Confirmed")
        )

        # Distribution by category.
        by_category: dict[str, dict[str, int]] = {}
        for cat in CATEGORIES:
            by_category[cat] = {
                "requests": sum(1 for r in reqs if r["category"] == cat),
                "available_stock": sum(int(d["quantity"]) for d in dons if d["category"] == cat and d["status"] in ("Available", "Partially Allocated")),
            }

        # Request status pipeline counts.
        pipeline = {
            "Pending": sum(1 for r in reqs if r["status"] in ("Pending", "Needs Info")),
            "Approved": sum(1 for r in reqs if r["status"] in ("Approved", "Partially Allocated")),
            "Assigned": sum(1 for r in reqs if r["status"] in ("Assigned", "Pickup Confirmed")),
            "In Transit": sum(1 for r in reqs if r["status"] == "In Transit"),
            "Delivered": fulfilled_requests,
            "Exception": sum(1 for r in reqs if r["status"] == "Exception"),
        }

        # Daily request & delivery trend (last 7 UTC days).
        trend = []
        for offset in range(6, -1, -1):
            day = (now_dt - timedelta(days=offset)).date().isoformat()
            trend.append({
                "date": day,
                "label": day[5:],
                "requests": sum(1 for r in reqs if (r["created_at"] or "").startswith(day)),
                "deliveries": sum(1 for d in dels if (d["delivered_at"] or "").startswith(day)),
            })

        # Area bottlenecks (unmet demand by Karachi area).
        area_unmet: dict[str, int] = {}
        for r in reqs:
            if r["status"] in ("Pending", "Needs Info", "Approved", "Partially Allocated"):
                rem = int(r["quantity"]) - int(r["quantity_allocated"])
                area_unmet[r["area"]] = area_unmet.get(r["area"], 0) + rem
        bottlenecks = [
            {"area": k, "unmet_units": v}
            for k, v in sorted(area_unmet.items(), key=lambda item: -item[1])[:6]
        ]

        return {
            "total_requests": total_requests,
            "pending_requests": pending_requests,
            "approved_requests": approved_requests,
            "fulfilled_requests": fulfilled_requests,
            "available_stock": available_stock,
            "allocated_stock": allocated_stock,
            "expired_batches": expired_batches,
            "active_volunteers": int(active_vols),
            "pending_pickups": pending_pickups,
            "in_progress_deliveries": in_progress_deliveries,
            "completed_deliveries": completed_deliveries,
            "failed_deliveries": failed_deliveries,
            "fulfillment_rate": fulfillment_rate,
            "utilization_rate": utilization_rate,
            "avg_wait_hours": avg_wait_hours,
            "perishable_units_routed": perishable_rescued,
            "by_category": by_category,
            "pipeline": pipeline,
            "trend": trend,
            "bottlenecks": bottlenecks,
            "is_synthetic_demo": any(bool(r["is_demo"]) for r in reqs) or any(bool(d["is_demo"]) for d in dons),
        }

    def _compute_donor_impact(self, conn: sqlite3.Connection, owner_id: int) -> dict[str, Any]:
        dons = conn.execute("SELECT * FROM donations WHERE owner = ?", (owner_id,)).fetchall()
        dels = conn.execute(
            """SELECT dl.quantity, dl.status, r.area, dn.category
               FROM deliveries dl JOIN donations dn ON dn.id = dl.donation_id JOIN requests r ON r.id = dl.request_id
               WHERE dn.owner = ?""",
            (owner_id,),
        ).fetchall()
        total_offered = sum(int(d["quantity_initial"]) for d in dons)
        total_available = sum(int(d["quantity"]) for d in dons if d["status"] in ("Available", "Partially Allocated"))
        total_delivered = sum(int(d["quantity"]) for d in dels if d["status"] == "Delivered")
        total_allocated = sum(int(d["quantity"]) for d in dels if d["status"] != "Cancelled")
        areas_served = sorted({d["area"] for d in dels if d["status"] != "Cancelled"})
        return {
            "total_donations": len(dons),
            "total_offered": total_offered,
            "total_available": total_available,
            "total_allocated": total_allocated,
            "total_delivered": total_delivered,
            "areas_served": areas_served,
            "deliveries_completed": sum(1 for d in dels if d["status"] == "Delivered"),
        }

    def _compute_volunteer_impact(self, conn: sqlite3.Connection, vol_id: int) -> dict[str, Any]:
        dels = conn.execute("SELECT status, quantity FROM deliveries WHERE volunteer = ?", (vol_id,)).fetchall()
        return {
            "assigned": sum(1 for d in dels if d["status"] == "Assigned"),
            "pickup_confirmed": sum(1 for d in dels if d["status"] == "Pickup Confirmed"),
            "in_transit": sum(1 for d in dels if d["status"] == "In Transit"),
            "delivered": sum(1 for d in dels if d["status"] == "Delivered"),
            "failed": sum(1 for d in dels if d["status"] == "Failed"),
            "units_delivered": sum(int(d["quantity"]) for d in dels if d["status"] == "Delivered"),
        }

    def export_audit_csv(self, session: dict[str, Any]) -> str:
        """Admin-only formula-injection-safe CSV export of audit trail."""
        self._require_role(session, "admin")
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT a.id, COALESCE(u.name, 'system') AS actor, a.actor_role, a.event,
                          a.entity_type, a.entity_id, a.detail, a.created_at
                   FROM audit a LEFT JOIN users u ON u.id = a.actor ORDER BY a.id DESC LIMIT 1000"""
            ).fetchall()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "actor", "actor_role", "event", "entity_type", "entity_id", "detail", "created_at"])
        for r in rows:
            writer.writerow([csv_safe_cell(r[k]) for k in ("id", "actor", "actor_role", "event", "entity_type", "entity_id", "detail", "created_at")])
        return buf.getvalue()
