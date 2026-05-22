"""Resolve app and config paths for dev and PyInstaller bundles."""

from __future__ import annotations

import sys
from pathlib import Path


def _frozen_bundle_dir() -> Path | None:
    if not getattr(sys, "frozen", False):
        return None
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(sys.executable).resolve().parent


def project_root() -> Path:
    """Source tree root (parent of ``src/``) when running from source."""
    return Path(__file__).resolve().parents[2]


def install_root() -> Path:
    """Directory for ``config.yaml`` and ``resources/`` (beside executable when packaged)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return project_root()


def config_yaml_path() -> Path:
    return install_root() / "config.yaml"
