"""Vercel serverless WSGI entrypoint for Khidmat AI.

Important persistence note:
- On Vercel serverless, the deployment filesystem is read-only; SQLite defaults
  to /tmp/khidmat.db (ephemeral across cold starts/regions).
- Suitable for hackathon preview/demo. For durable real-world welfare records,
  host via Docker/VPS with a persistent /data volume (or migrate to PostgreSQL).
- Never hardcode secrets here; configure GEMINI_API_KEY and production overrides
  in Vercel Project Settings > Environment Variables.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Safe Vercel defaults (never disables the APP_ENV=production DEMO_MODE=1 refusal).
if os.getenv("VERCEL"):
    os.environ.setdefault("KHIDMAT_DB", "/tmp/khidmat.db")
    os.environ.setdefault("APP_ENV", "staging")
    os.environ.setdefault("DEMO_MODE", "1")
    os.environ.setdefault("SEED_DEMO_DATA", "1")
    os.environ.setdefault("SECURE_COOKIE", "1")
    os.environ.setdefault("TRUST_PROXY", "1")

from khidmat.wsgi import application  # noqa: E402

# Vercel Python runtime detects WSGI callable named `app` (and `application`).
app = application
