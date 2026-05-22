"""Compile-check Qt modules (no display required)."""

from __future__ import annotations

import compileall
import unittest
from pathlib import Path


class QtCompileTests(unittest.TestCase):
    def test_ticker_qt_modules_compile(self) -> None:
        root = Path(__file__).resolve().parents[1] / "src" / "ticker"
        for name in (
            "qt_format.py",
            "qt_icons.py",
            "qt_widgets.py",
            "qt_data.py",
            "qt_app.py",
            "main.py",
        ):
            path = root / name
            self.assertTrue(path.is_file(), path)
            ok = compileall.compile_file(str(path), quiet=1)
            self.assertTrue(ok, name)

    def test_pyqt6_import(self) -> None:
        try:
            from PyQt6.QtWidgets import QApplication  # noqa: F401
        except ImportError:
            self.skipTest("PyQt6 not installed")

    def test_qt_icons_import(self) -> None:
        try:
            from PyQt6.QtWidgets import QApplication  # noqa: F401
        except ImportError:
            self.skipTest("PyQt6 not installed")
        from ticker import qt_icons

        self.assertIn("gold", qt_icons.QUOTE_ICON_COLORS)
        self.assertTrue(qt_icons.is_quote_svg_icon_key("cpu"))
        try:
            from PyQt6.QtSvg import QSvgRenderer  # noqa: F401

            self.assertTrue(qt_icons.has_qt_svg())
        except ImportError:
            self.assertFalse(qt_icons.has_qt_svg())


if __name__ == "__main__":
    unittest.main()
