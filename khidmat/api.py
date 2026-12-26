"""HTTP transport layer: REST routing, static asset serving, CSRF/Origin checks, structured logging."""

from __future__ import annotations

import json
import logging
import mimetypes
import re
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .config import STATIC_DIR, Settings
from .security import build_security_headers, constant_time_equal, safe_error_payload
from .service import KhidmatService
from .validation import AppError, ValidationError, clean_int, require_dict

logger = logging.getLogger("khidmat")

_REQ_REVIEW_RE = re.compile(r"^/api/requests/(\d+)/review$")
_REQ_ITEM_RE = re.compile(r"^/api/requests/(\d+)$")
_DON_WITHDRAW_RE = re.compile(r"^/api/donations/(\d+)/withdraw$")
_DEL_ACTION_RE = re.compile(r"^/api/deliveries/(\d+)/(pickup-confirm|transit|deliver|issue|resolve)$")
_USER_STATUS_RE = re.compile(r"^/api/users/(\d+)/status$")

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
}


class ApiRouter:
    """Transport-agnostic request dispatcher shared by ThreadingHTTPServer and WSGI."""

    def __init__(self, service: KhidmatService, settings: Settings):
        self.service = service
        self.settings = settings
        self._static_root = STATIC_DIR.resolve()

    def _extract_cookie_sid(self, cookie_header: str) -> str | None:
        if not cookie_header:
            return None
        try:
            jar = SimpleCookie(cookie_header)
        except CookieError:
            return None
        return jar["sid"].value if "sid" in jar else None

    def _cookie_header(self, token: str, max_age: int) -> str:
        parts = [f"sid={token}", "HttpOnly", "SameSite=Strict", "Path=/", f"Max-Age={max_age}"]
        if self.settings.secure_cookie:
            parts.append("Secure")
        return "; ".join(parts)

    def _client_ip(self, remote_addr: str, headers: dict[str, str]) -> str:
        if self.settings.trust_proxy:
            xff = headers.get("x-forwarded-for", "")
            if xff:
                return xff.split(",")[0].strip()[:64]
        return (remote_addr or "unknown")[:64]

    def _check_host(self, host: str) -> bool:
        if not self.settings.allowed_hosts:
            return True
        clean_host = host.split(":")[0].strip().lower()
        return clean_host in self.settings.allowed_hosts or host.strip().lower() in self.settings.allowed_hosts

    def _check_origin(self, headers: dict[str, str]) -> bool:
        origin = headers.get("origin")
        if not origin:
            return True
        host = headers.get("host", "")
        allowed = {f"http://{host}", f"https://{host}"}
        if origin in allowed:
            return True
        return False

    def _serve_static(self, rel_path: str) -> tuple[int, list[tuple[str, str]], bytes]:
        if rel_path in ("", "/"):
            target = (self._static_root / "index.html").resolve()
        else:
            cleaned = rel_path.lstrip("/")
            if cleaned.startswith("static/"):
                cleaned = cleaned[len("static/"):]
            target = (self._static_root / cleaned).resolve()

        # Strict path traversal guard.
        if not str(target).startswith(str(self._static_root)) or not target.is_file():
            # Fallback to SPA index only for clean HTML routes without extensions.
            if "." not in Path(rel_path).name and not rel_path.startswith("/api/"):
                target = (self._static_root / "index.html").resolve()
            else:
                headers = [("Content-Type", "application/json")] + build_security_headers(secure_cookie=self.settings.secure_cookie)
                return 404, headers, json.dumps(safe_error_payload("Not found", "not_found")).encode("utf-8")

        ext = target.suffix.lower()
        ctype = _CONTENT_TYPES.get(ext) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        is_html = ext == ".html"
        headers = [("Content-Type", ctype)] + build_security_headers(is_html=is_html, secure_cookie=self.settings.secure_cookie)
        if not is_html:
            headers.append(("Cache-Control", "public, max-age=300"))
        return 200, headers, target.read_bytes()

    def dispatch(
        self,
        method: str,
        raw_path: str,
        headers_in: dict[str, str],
        body_bytes: bytes,
        remote_addr: str = "127.0.0.1",
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        headers = {k.lower(): v for k, v in headers_in.items()}
        parsed_url = urlsplit(raw_path)
        path = parsed_url.path or "/"
        query = parse_qs(parsed_url.query, keep_blank_values=False)

        if not self._check_host(headers.get("host", "")):
            return self._json(400, safe_error_payload("Invalid Host header", "invalid_host"))

        if not path.startswith("/api/"):
            if method not in ("GET", "HEAD"):
                return self._json(405, safe_error_payload("Method not allowed", "method_not_allowed"))
            status, resp_headers, content = self._serve_static(path)
            return status, resp_headers, (b"" if method == "HEAD" else content)

        ip_addr = self._client_ip(remote_addr, headers)
        extra_headers: list[tuple[str, str]] = []

        try:
            # Public endpoints.
            if method == "GET" and path == "/api/health":
                return self._json(200, self.service.health())
            if method == "GET" and path == "/api/ready":
                return self._json(200, self.service.readiness())
            if method == "GET" and path == "/api/meta":
                return self._json(200, self.service.get_meta())

            # State-changing request guards.
            payload: dict[str, Any] = {}
            if method in ("POST", "PATCH", "PUT", "DELETE"):
                if headers.get("transfer-encoding"):
                    raise AppError("Unsupported transfer encoding.", status_code=400, code="bad_encoding")
                if not self._check_origin(headers):
                    raise AppError("Origin denied.", status_code=403, code="origin_denied")
                ctype = headers.get("content-type", "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    raise AppError("Content-Type must be application/json.", status_code=415, code="unsupported_media_type")
                if len(body_bytes) == 0:
                    raise AppError("Request body is required.", status_code=400, code="empty_body")
                if len(body_bytes) > self.settings.max_body_bytes:
                    raise AppError("Payload too large.", status_code=413, code="payload_too_large")
                try:
                    payload = require_dict(json.loads(body_bytes.decode("utf-8")))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise AppError("Malformed JSON payload.", status_code=400, code="invalid_json") from exc

            # Auth endpoints (pre-session).
            if method == "POST" and path == "/api/login":
                res = self.service.login(payload, ip_addr)
                tok = res.pop("session_token")
                extra_headers.append(("Set-Cookie", self._cookie_header(tok, self.settings.session_ttl_seconds)))
                return self._json(200, res, extra_headers)
            if method == "POST" and path == "/api/register":
                res = self.service.register(payload, ip_addr)
                tok = res.pop("session_token")
                extra_headers.append(("Set-Cookie", self._cookie_header(tok, self.settings.session_ttl_seconds)))
                return self._json(201, res, extra_headers)

            # Session authentication.
            raw_sid = self._extract_cookie_sid(headers.get("cookie", ""))
            session = self.service.get_session(raw_sid)
            if not session:
                raise AppError("Sign in required.", status_code=401, code="unauthorized")

            # Logout clears cookie immediately.
            if method == "POST" and path == "/api/logout":
                self._verify_csrf(headers, session, required_for_browser=False)
                res = self.service.logout(raw_sid, session, ip_addr)
                extra_headers.append(("Set-Cookie", self._cookie_header("", 0)))
                return self._json(200, res, extra_headers)

            # Enforce CSRF synchronizer token on all other state-changing API routes.
            if method in ("POST", "PATCH", "PUT", "DELETE"):
                self._verify_csrf(headers, session, required_for_browser=True)

            # Authenticated GET endpoints.
            if method == "GET":
                if path == "/api/me":
                    return self._json(200, {
                        "user": {
                            "id": session["user_id"],
                            "name": session["name"],
                            "display_name": session["display_name"],
                            "role": session["role"],
                            "preferred_language": session["preferred_language"],
                            "service_area": session["service_area"],
                        },
                        "csrf_token": session["csrf_token"],
                    })
                if path == "/api/data":
                    return self._json(200, self.service.get_dashboard_data(session))
                if path == "/api/matches":
                    return self._json(200, self.service.get_matches(session))
                if path == "/api/analytics":
                    data = self.service.get_dashboard_data(session)
                    if session["role"] != "admin":
                        return self._json(200, data["analytics"] or {})
                    return self._json(200, data["analytics"])
                if path == "/api/audit/export":
                    csv_text = self.service.export_audit_csv(session)
                    hdrs = [
                        ("Content-Type", "text/csv; charset=utf-8"),
                        ("Content-Disposition", 'attachment; filename="khidmat-audit.csv"'),
                        ("Cache-Control", "no-store"),
                    ] + build_security_headers(secure_cookie=self.settings.secure_cookie)
                    return 200, hdrs, csv_text.encode("utf-8")
                raise AppError("Not found.", status_code=404, code="not_found")

            # Authenticated POST/PATCH endpoints.
            if path == "/api/password" and method == "POST":
                return self._json(200, self.service.change_password(session, payload, ip_addr))
            if path == "/api/profile/language" and method == "POST":
                return self._json(200, self.service.update_profile_language(session, payload))
            if path in ("/api/request", "/api/requests") and method == "POST":
                return self._json(200, self.service.create_request(session, payload, ip_addr))
            if path in ("/api/donation", "/api/donations") and method == "POST":
                return self._json(200, self.service.create_donation(session, payload, ip_addr))
            if path == "/api/allocate" and method == "POST":
                return self._json(200, self.service.allocate(session, payload, ip_addr))
            if path == "/api/pickup" and method == "POST":
                return self._json(200, self.service.confirm_pickup(session, clean_int(payload.get("id"), "id", maximum=10_000_000), ip_addr))
            if path == "/api/transit" and method == "POST":
                return self._json(200, self.service.start_transit(session, clean_int(payload.get("id"), "id", maximum=10_000_000), ip_addr))
            if path == "/api/deliver" and method == "POST":
                return self._json(200, self.service.complete_delivery(session, clean_int(payload.get("id"), "id", maximum=10_000_000), ip_addr, payload.get("handover_code", "")))
            if path in ("/api/ai", "/api/ai/analyze") and method == "POST":
                return self._json(200, self.service.analyze_request_ai(session, payload, ip_addr))
            if path == "/api/users" and method == "POST":
                return self._json(201, self.service.create_user(session, payload, ip_addr))
            if path == "/api/notifications/read" and method == "POST":
                return self._json(200, self.service.mark_notifications_read(session, payload))

            m_review = _REQ_REVIEW_RE.match(path)
            if m_review and method == "POST":
                return self._json(200, self.service.review_request(session, int(m_review.group(1)), payload, ip_addr))

            m_req = _REQ_ITEM_RE.match(path)
            if m_req and method in ("POST", "PATCH"):
                return self._json(200, self.service.update_beneficiary_request(session, int(m_req.group(1)), payload, ip_addr))

            m_don_wd = _DON_WITHDRAW_RE.match(path)
            if m_don_wd and method == "POST":
                return self._json(200, self.service.withdraw_donation(session, int(m_don_wd.group(1)), ip_addr))

            m_del = _DEL_ACTION_RE.match(path)
            if m_del and method == "POST":
                del_id = int(m_del.group(1))
                action = m_del.group(2)
                if action == "pickup-confirm":
                    return self._json(200, self.service.confirm_pickup(session, del_id, ip_addr))
                if action == "transit":
                    return self._json(200, self.service.start_transit(session, del_id, ip_addr))
                if action == "deliver":
                    return self._json(200, self.service.complete_delivery(session, del_id, ip_addr, payload.get("handover_code", "")))
                if action == "issue":
                    return self._json(200, self.service.report_delivery_issue(session, del_id, payload, ip_addr))
                if action == "resolve":
                    return self._json(200, self.service.resolve_delivery(session, del_id, payload, ip_addr))

            m_user = _USER_STATUS_RE.match(path)
            if m_user and method == "POST":
                return self._json(200, self.service.set_user_active(session, int(m_user.group(1)), payload, ip_addr))

            raise AppError("Not found.", status_code=404, code="not_found")

        except ValidationError as exc:
            return self._json(exc.status_code, safe_error_payload(exc.message, "validation_error", {"field": exc.field_name}))
        except AppError as exc:
            return self._json(exc.status_code, safe_error_payload(exc.message, exc.code))
        except Exception:
            logger.exception("Unhandled error handling %s %s", method, path)
            return self._json(500, safe_error_payload("An unexpected server error occurred.", "internal_error"))

    def _verify_csrf(self, headers: dict[str, str], session: dict[str, Any], *, required_for_browser: bool) -> None:
        token = headers.get("x-csrf-token")
        # Require CSRF token whenever header is provided OR whenever request comes from a browser Origin/Referer.
        if token is not None:
            if not constant_time_equal(token, session["csrf_token"]):
                raise AppError("Invalid CSRF token.", status_code=403, code="csrf_failed")
            return
        if required_for_browser and (headers.get("origin") or headers.get("referer") or headers.get("sec-fetch-site")):
            raise AppError("Missing CSRF token.", status_code=403, code="csrf_missing")

    def _json(
        self,
        status: int,
        obj: Any,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        headers = [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Cache-Control", "no-store"),
        ] + build_security_headers(secure_cookie=self.settings.secure_cookie)
        if extra_headers:
            headers.extend(extra_headers)
        return status, headers, body


def make_http_handler(router: ApiRouter) -> type[BaseHTTPRequestHandler]:
    class KhidmatHTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            logger.info("%s %s", self.address_string(), fmt % args)

        def _handle(self, method: str) -> None:
            body = b""
            if method in ("POST", "PATCH", "PUT", "DELETE"):
                raw_len = self.headers.get("Content-Length", "0")
                try:
                    content_len = int(raw_len)
                except ValueError:
                    status, hdrs, out = router._json(400, safe_error_payload("Invalid Content-Length header.", "bad_request"))
                    self._write(status, hdrs, out)
                    return
                if content_len < 0:
                    status, hdrs, out = router._json(400, safe_error_payload("Invalid Content-Length header.", "bad_request"))
                    self._write(status, hdrs, out)
                    return
                max_read = router.settings.max_body_bytes + 1
                if content_len > router.settings.max_body_bytes:
                    status, hdrs, out = router._json(413, safe_error_payload("Payload too large.", "payload_too_large"))
                    self._write(status, hdrs, out)
                    return
                if content_len > 0:
                    body = self.rfile.read(min(content_len, max_read))

            hdr_dict = {k: v for k, v in self.headers.items()}
            status, hdrs, out = router.dispatch(method, self.path, hdr_dict, body, self.client_address[0])
            self._write(status, hdrs, out)

        def _write(self, status: int, hdrs: list[tuple[str, str]], out: bytes) -> None:
            self.send_response(status)
            for k, v in hdrs:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(out)))
            self.send_header("Connection", "close")
            self.end_headers()
            if out:
                self.wfile.write(out)

        def do_GET(self) -> None:
            self._handle("GET")

        def do_HEAD(self) -> None:
            self._handle("HEAD")

        def do_POST(self) -> None:
            self._handle("POST")

        def do_PATCH(self) -> None:
            self._handle("PATCH")

        def do_PUT(self) -> None:
            self._handle("PUT")

        def do_DELETE(self) -> None:
            self._handle("DELETE")

    return KhidmatHTTPHandler
