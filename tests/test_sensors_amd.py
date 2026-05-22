"""AMD GPU temp helpers — runnable without AMDGPU hardware.

Mock sysfs (manual check on a machine without a GPU):

  mkdir -p /tmp/ticker-mock-sys/class/drm/card0/device/hwmon/hwmon0
  echo amdgpu > /tmp/ticker-mock-sys/class/drm/card0/device/hwmon/hwmon0/name
  echo 55250 > /tmp/ticker-mock-sys/class/drm/card0/device/hwmon/hwmon0/temp1_input

Unit tests below exercise parsing and hwmon math only.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ticker.services.sensors import (
    _amdgpu_hwmon_candidates,
    _amdgpu_sysfs_temp,
    _hwmon_temp_celsius,
    _is_amdgpu_hwmon,
    _parse_sensors_amdgpu_temps,
    _select_amdgpu_hwmon_temp,
)


class TestAmdGpuSensors(unittest.TestCase):
    def test_hwmon_millidegrees_to_celsius(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hwmon = Path(tmp) / "hwmon0"
            hwmon.mkdir()
            (hwmon / "temp1_input").write_text("55250\n")
            self.assertEqual(_hwmon_temp_celsius(hwmon), 55.2)

    def test_is_amdgpu_hwmon_by_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hwmon = Path(tmp) / "hwmon0"
            hwmon.mkdir()
            (hwmon / "name").write_text("amdgpu\n")
            self.assertTrue(_is_amdgpu_hwmon(hwmon))

    def test_parse_sensors_amdgpu_block(self) -> None:
        sample = """
amdgpu-pci-0300
Adapter: PCI adapter
          vddgfx:      850.00 mV
edge:         +52.0°C  (high = +95.0°C, crit = +105.0°C)
junction:     +55.0°C  (high = +110.0°C, crit = +115.0°C)

k10temp-pci-00c3
Adapter: PCI adapter
Tctl:         +42.0°C
"""
        self.assertEqual(_parse_sensors_amdgpu_temps(sample), 55.0)

    def test_parse_sensors_no_amd_block(self) -> None:
        self.assertIsNone(_parse_sensors_amdgpu_temps("coretemp-isa-0000\nCore 0: +40.0°C\n"))

    def test_amdgpu_sysfs_prefers_junction_over_edge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hwmon = Path(tmp) / "hwmon0"
            hwmon.mkdir()
            (hwmon / "name").write_text("amdgpu\n")
            (hwmon / "temp1_input").write_text("40000\n")
            (hwmon / "temp1_label").write_text("edge\n")
            (hwmon / "temp2_input").write_text("55250\n")
            (hwmon / "temp2_label").write_text("junction\n")
            candidates = _amdgpu_hwmon_candidates(hwmon)
            self.assertEqual(
                _select_amdgpu_hwmon_temp(candidates, hwmon_dir=hwmon),
                55.2,
            )

    def test_amdgpu_sysfs_skips_stale_40_edge_when_other_temps_vary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hwmon = Path(tmp) / "hwmon0"
            hwmon.mkdir()
            (hwmon / "name").write_text("amdgpu\n")
            (hwmon / "temp1_input").write_text("40000\n")
            (hwmon / "temp1_label").write_text("edge\n")
            (hwmon / "temp3_input").write_text("60000\n")
            (hwmon / "temp3_label").write_text("mem\n")
            candidates = _amdgpu_hwmon_candidates(hwmon)
            self.assertEqual(
                _select_amdgpu_hwmon_temp(candidates, hwmon_dir=hwmon),
                60.0,
            )

    def test_amdgpu_sysfs_mock_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hwmon = root / "class" / "drm" / "card0" / "device" / "hwmon" / "hwmon0"
            hwmon.mkdir(parents=True)
            (hwmon / "name").write_text("amdgpu\n")
            (hwmon / "temp1_input").write_text("48000\n")
            (hwmon / "temp1_label").write_text("edge\n")

            # Patch glob to our mock tree (no real GPU required).
            import ticker.services.sensors as mod

            original_glob = mod.glob.glob

            def mock_glob(pattern: str) -> list[str]:
                if pattern.startswith("/sys/class/drm"):
                    return [str(hwmon)]
                if pattern.startswith("/sys/class/hwmon"):
                    return []
                return original_glob(pattern)

            mod.glob.glob = mock_glob
            try:
                self.assertEqual(_amdgpu_sysfs_temp(), 48.0)
            finally:
                mod.glob.glob = original_glob


if __name__ == "__main__":
    unittest.main()
