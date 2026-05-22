#!/usr/bin/env bash
# Build PyInstaller onedir bundle (dist/ticker/) with PyQt6 UI.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" == Linux ]]; then
  missing=()
  for pkg in qt6-base python-pyqt6; do
    if ! pacman -Q "$pkg" &>/dev/null; then
      missing+=("$pkg")
    fi
  done
  if ((${#missing[@]} > 0)); then
    echo "Missing Arch packages (Qt6 ticker UI):" >&2
    printf '  %s\n' "${missing[@]}" >&2
    echo "Install: sudo pacman -S qt6-base python-pyqt6" >&2
    exit 1
  fi
fi

if command -v uv >/dev/null 2>&1; then
  uv sync --group packaging
  if ! uv run python -c "from PyQt6.QtWidgets import QApplication" 2>/dev/null; then
    echo "PyQt6 not importable in venv. Install pacman packages above, then: uv sync" >&2
    exit 1
  fi
  uv run pyinstaller --noconfirm --clean ticker.spec
else
  python -m pip install -q pyinstaller pyinstaller-hooks-contrib PyQt6
  if ! python -c "from PyQt6.QtWidgets import QApplication" 2>/dev/null; then
    echo "PyQt6 not importable. Install qt6-base python-pyqt6, then retry." >&2
    exit 1
  fi
  pyinstaller --noconfirm --clean ticker.spec
fi

EXE="$ROOT/dist/ticker/ticker"
if [[ -x "$EXE" ]]; then
  echo "Release bundle: $EXE"
  echo "Runtime still needs: qt6-base (system Qt libs, not fully inside the bundle)."
else
  echo "Build finished; expected executable at dist/ticker/ticker" >&2
  exit 1
fi
