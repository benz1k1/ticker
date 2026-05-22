"""Start FastAPI in a background thread and open the Qt6 ticker window."""

from __future__ import annotations

import os
import sys
import threading
import time

import httpx
import uvicorn
from loguru import logger

from ticker.api import app
from ticker.config import get_config
from ticker.logging_config import configure_logging_from_env
from ticker.qt_app import run_qt_app

API_READY_TIMEOUT = 45.0
API_READY_POLL = 0.25


def _external_api() -> bool:
    return os.environ.get("TICKER_EXTERNAL_API", "").strip() in ("1", "true", "yes")


def _start_api() -> None:
    cfg = get_config()
    config = uvicorn.Config(
        app,
        host=cfg.api.host,
        port=cfg.api.port,
        log_level="error",
        access_log=False,
    )
    server = uvicorn.Server(config)
    server.run()


def _wait_for_api_ready(host: str, port: int, timeout: float = API_READY_TIMEOUT) -> bool:
    """Block until embedded uvicorn serves /api/health."""
    url = f"http://{host}:{port}/api/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(url, timeout=1.5)
            if resp.status_code == 200:
                return True
        except (httpx.HTTPError, OSError):
            pass
        time.sleep(API_READY_POLL)
    logger.error("API not ready after {:.0f}s ({})", timeout, url)
    return False


def main() -> None:
    configure_logging_from_env()
    cfg = get_config()

    if not _external_api():
        api_thread = threading.Thread(target=_start_api, daemon=True)
        api_thread.start()
        if not _wait_for_api_ready(cfg.api.host, cfg.api.port):
            logger.warning(
                "Opening UI before API health check passed; external HTTP clients may retry"
            )
    else:
        if not _wait_for_api_ready(cfg.api.host, cfg.api.port):
            logger.warning("External API not reachable at startup")

    sys.exit(run_qt_app(cfg))


if __name__ == "__main__":
    main()
