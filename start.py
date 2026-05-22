#!/usr/bin/env python3
"""Start Ticker: launch PyQt6 app via project venv (uv or .venv)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"

_USAGE = """\
Default:
  python start.py

Runs: uv run python -m ticker.main  (or .venv/bin/python when uv is absent)

Requires project deps (uv sync) and PyQt6 + Qt6 on Linux.
"""

_QT_DEPS_HELP = """\
PyQt6 could not be imported.

Arch Linux — install native Qt packages:
  sudo pacman -S qt6-base qt6-svg python-pyqt6

Then sync the project venv:
  cd ticker && uv sync

See README.md for details.
"""

_QT_SVG_HELP = """\
PyQt6.QtSvg is unavailable (QSvgRenderer needs QtSvg).

Arch Linux — install SVG support:
  sudo pacman -S qt6-svg

Full Qt stack (if not installed yet):
  sudo pacman -S qt6-base qt6-svg python-pyqt6

Then: cd ticker && uv sync
"""


def _qt_deps_hint(stderr: str = "") -> str | None:
    if stderr and ("QtSvg" in stderr or "QSvgRenderer" in stderr):
        return _QT_SVG_HELP
    if stderr and ("PyQt6" in stderr or "QtWidgets" in stderr):
        return _QT_DEPS_HELP
    try:
        from PyQt6.QtWidgets import QApplication  # noqa: F401
    except ImportError:
        return _QT_DEPS_HELP
    try:
        from PyQt6.QtSvg import QSvgRenderer  # noqa: F401
    except ImportError:
        return _QT_SVG_HELP
    return None


def _print_qt_deps_help(stderr: str = "") -> None:
    hint = _qt_deps_hint(stderr)
    if hint:
        print(hint)


def _ensure_src_path() -> None:
    src = str(SRC)
    if src not in sys.path:
        sys.path.insert(0, src)


def _load_api_host_port() -> tuple[str, int]:
    _ensure_src_path()
    from ticker.config import get_config

    cfg = get_config()
    return cfg.api.host, cfg.api.port


def _api_url(host: str, port: int) -> str:
    return f"http://{host}:{port}"


def _uv_available() -> bool:
    return shutil.which("uv") is not None


def _venv_python() -> Path:
    return ROOT / ".venv" / "bin" / "python"


def _venv_available() -> bool:
    return _venv_python().is_file()


def _preflight_runtime() -> bool:
    if _uv_available() or _venv_available():
        return True
    print(
        "Project venv not found and uv is not on PATH.\n"
        "Install dependencies:\n"
        "  cd ticker && uv sync",
        file=sys.stderr,
    )
    return False


def _subprocess_env() -> dict[str, str]:
    env = os.environ.copy()
    venv_bin = ROOT / ".venv" / "bin"
    if venv_bin.is_dir():
        env["PATH"] = f"{venv_bin}{os.pathsep}{env.get('PATH', '')}"
    return env


def _format_cmd(cmd: list[str]) -> str:
    return " ".join(cmd)


def _python_module_cmd(module: str) -> list[str]:
    if _uv_available():
        return ["uv", "run", "python", "-m", module]
    if _venv_available():
        return [str(_venv_python()), "-m", module]
    return [sys.executable, "-m", module]


def _run_app() -> int:
    if not _preflight_runtime():
        return 1
    cmd = _python_module_cmd("ticker.main")
    host, port = _load_api_host_port()
    api = _api_url(host, port)
    print("Ticker")
    print(f"  Command  {_format_cmd(cmd)}")
    print(f"  API      {api}")
    print("  UI       PyQt6 (python -m ticker.main)")
    print("Press Ctrl+C to stop.\n")
    hint = _qt_deps_hint()
    if hint:
        print(hint, file=sys.stderr)
        return 1
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            env=_subprocess_env(),
            stderr=subprocess.PIPE,
            text=True,
        )
    except KeyboardInterrupt:
        return 0
    if proc.returncode != 0 and proc.stderr:
        print(proc.stderr.rstrip(), file=sys.stderr)
        _print_qt_deps_help(proc.stderr)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start Ticker (PyQt6 desktop strip).",
        epilog=_USAGE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.parse_args()
    return _run_app()


if __name__ == "__main__":
    raise SystemExit(main())
