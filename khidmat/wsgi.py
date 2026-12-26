"""PEP 3333 WSGI entrypoint for production servers (e.g., Gunicorn, Waitress)."""

from __future__ import annotations

import os
from http import HTTPStatus
from typing import Callable, Iterable

from .api import ApiRouter
from .config import load_settings
from .db import Database
from .service import KhidmatService


def create_app() -> tuple[Callable, ApiRouter]:
    settings = load_settings()
    if settings.is_production and os.getenv("DATABASE_URL"):
        from .postgres import PostgresDatabase
        database = PostgresDatabase(os.environ["DATABASE_URL"])
    else:
        database = Database(settings.db_path)
    database.init_and_migrate(settings)
    service = KhidmatService(database, settings)
    router = ApiRouter(service, settings)

    def wsgi_app(environ: dict, start_response: Callable) -> Iterable[bytes]:
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO") or "/"
        qs = environ.get("QUERY_STRING", "")
        raw_path = f"{path}?{qs}" if qs else path

        headers: dict[str, str] = {}
        if environ.get("CONTENT_TYPE"):
            headers["content-type"] = environ["CONTENT_TYPE"]
        if environ.get("CONTENT_LENGTH"):
            headers["content-length"] = environ["CONTENT_LENGTH"]
        for k, v in environ.items():
            if k.startswith("HTTP_"):
                headers[k[5:].replace("_", "-").lower()] = v

        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        body = b""
        if length > 0:
            max_bytes = settings.max_body_bytes + 1
            body = environ["wsgi.input"].read(min(length, max_bytes))

        remote_addr = environ.get("REMOTE_ADDR", "127.0.0.1")
        status_code, resp_headers, out = router.dispatch(method, raw_path, headers, body, remote_addr)
        reason = HTTPStatus(status_code).phrase if status_code in HTTPStatus._value2member_map_ else "OK"
        resp_headers = list(resp_headers) + [("Content-Length", str(len(out)))]
        start_response(f"{status_code} {reason}", resp_headers)
        return [out]

    return wsgi_app, router


application, router = create_app()
