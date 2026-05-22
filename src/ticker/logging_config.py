"""Loguru configuration for ticker."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from loguru import logger

# Primary backend log (systemd / packaged installs).
# No fallback path: if missing, file logging stays disabled (console only).
# Optional: sudo mkdir -p /var/log/ticker && sudo chown "$USER" /var/log/ticker
DEFAULT_FILE_LOG_PATH = Path("/var/log/ticker/ticker.log")

_FILE_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}"
)
_CONSOLE_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan> - "
    "<level>{message}</level>"
)

_ROTATION = "10 MB"
_RETENTION = "7 days"

_SECRET_RE = re.compile(
    r"(?i)\b((?:password|passwd|api[_-]?key|secret|token|authorization|bearer)"
    r")\s*[=:]\s*(\S+)"
)

_logging_configured = False
_active_log_path: Path | None = None


def _redact_secrets(record: dict) -> bool:
    """Drop or redact common secret patterns from log messages."""
    message = record["message"]
    if isinstance(message, str) and _SECRET_RE.search(message):
        record["message"] = _SECRET_RE.sub(r"\1=***", message)
    return True


def _parent_writable(path: Path) -> bool:
    parent = path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        probe = parent / ".ticker_log_write_probe"
        probe.write_text("", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def configured_log_path(configured: str | Path | None = None) -> Path:
    """Return the configured log file path (default when unset)."""
    return Path(configured) if configured else DEFAULT_FILE_LOG_PATH


def setup_logging(
    *,
    level: str = "WARNING",
    file_path: str | Path | None = None,
) -> Path | None:
    """Configure stderr and optional rotating file sink. Returns file path if used."""
    global _logging_configured, _active_log_path
    if _logging_configured:
        return _active_log_path

    logger.remove()
    logger.add(
        sys.stderr,
        level=level,
        format=_CONSOLE_FORMAT,
        filter=_redact_secrets,
    )

    target = configured_log_path(file_path)
    if _parent_writable(target):
        target.parent.mkdir(parents=True, exist_ok=True)
        logger.add(
            target,
            level=level,
            format=_FILE_FORMAT,
            rotation=_ROTATION,
            retention=_RETENTION,
            encoding="utf-8",
            filter=_redact_secrets,
        )
        _active_log_path = target
    else:
        logger.warning("Cannot write log file at {}; file logging disabled", target)
        _active_log_path = None

    _logging_configured = True
    return _active_log_path


def configure_logging_from_env() -> Path | None:
    """Apply logging using config.yaml and TICKER_LOG_LEVEL."""
    from ticker.config import get_config

    cfg = get_config()
    return setup_logging(
        level=os.environ.get("TICKER_LOG_LEVEL", "WARNING"),
        file_path=cfg.logging.path,
    )
