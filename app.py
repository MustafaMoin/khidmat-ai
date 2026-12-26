"""Khidmat AI — Entrypoint for local development server and database maintenance CLI."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
from http.server import ThreadingHTTPServer

from khidmat.api import ApiRouter, make_http_handler
from khidmat.config import load_settings
from khidmat.db import Database, backup_sqlite_db
from khidmat.service import KhidmatService


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        })


def _configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonLogFormatter())
    root = logging.getLogger("khidmat")
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level, logging.INFO))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Khidmat AI welfare operations platform")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="Run HTTP server (default)")
    sub.add_parser("migrate", help="Initialize or migrate SQLite database and exit")
    backup_p = sub.add_parser("backup", help="Create a consistent SQLite backup")
    backup_p.add_argument("destination", help="Destination backup file path")
    args = parser.parse_args(argv)

    settings = load_settings()
    _configure_logging(settings.log_level)
    logger = logging.getLogger("khidmat")

    database = Database(settings.db_path)
    database.init_and_migrate(settings)

    if args.command == "migrate":
        logger.info("Database schema initialized/migrated at %s", settings.db_path)
        return 0
    if args.command == "backup":
        out_path = backup_sqlite_db(settings.db_path, args.destination)
        logger.info("Backup created at %s", out_path)
        return 0

    service = KhidmatService(database, settings)
    router = ApiRouter(service, settings)
    handler_cls = make_http_handler(router)
    server = ThreadingHTTPServer((settings.host, settings.port), handler_cls)

    def _shutdown(signum: int, _frame: object) -> None:
        logger.info("Received signal %s; shutting down gracefully.", signum)
        server.shutdown()

    signal.signal(signal.SIGINT, _shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _shutdown)

    logger.info(
        "Khidmat AI started on http://%s:%s (env=%s, demo_mode=%s, gemini_configured=%s)",
        settings.host, settings.port, settings.app_env, settings.demo_mode, settings.gemini_configured,
    )
    if settings.demo_mode:
        logger.warning(
            "DEMO_MODE is enabled: demo accounts share a synthetic password. Never expose publicly."
        )
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
