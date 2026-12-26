"""Vercel WSGI entrypoint. Production uses persistent PostgreSQL."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import parse_qsl, urlencode

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if os.getenv("VERCEL"):
    os.environ.update(APP_ENV="production", DEMO_MODE="0", SEED_DEMO_DATA="0",
                      SECURE_COOKIE="1", TRUST_PROXY="1", SKIP_DOTENV="1")
    if not os.getenv("DATABASE_URL") or not os.getenv("ADMIN_PASSWORD"):
        raise RuntimeError("DATABASE_URL and ADMIN_PASSWORD are required on Vercel.")

from khidmat.wsgi import application as _base_application  # noqa: E402


def _restore_path_middleware(wsgi_app: Callable) -> Callable:
    """Restore the original request path after Vercel's catch-all rewrite to /api/index."""

    def wrapper(environ: dict, start_response: Callable) -> Iterable[bytes]:
        path_info = environ.get("PATH_INFO") or "/"
        qs = environ.get("QUERY_STRING") or ""
        if path_info in ("/api/index", "/api/index.py") or "__khidmat_path=" in qs:
            pairs = parse_qsl(qs, keep_blank_values=True)
            restored = None
            kept: list[tuple[str, str]] = []
            for k, v in pairs:
                if k == "__khidmat_path" and restored is None:
                    restored = v
                else:
                    kept.append((k, v))
            if restored is not None:
                clean_path = restored if restored.startswith("/") else "/" + restored
                environ = dict(environ)
                environ["PATH_INFO"] = clean_path or "/"
                environ["QUERY_STRING"] = urlencode(kept, doseq=True)
            elif path_info in ("/api/index", "/api/index.py"):
                environ = dict(environ)
                environ["PATH_INFO"] = "/"
        return wsgi_app(environ, start_response)

    return wrapper


application = _restore_path_middleware(_base_application)
# Vercel Python runtime detects WSGI callable named `app` (and `application`).
app = application
