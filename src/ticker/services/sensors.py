"""CPU and GPU temperature readers for Linux."""

from __future__ import annotations

import glob
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

import psutil
from loguru import logger

_cache: dict | None = None
_cache_at: float = 0.0
_ttl_seconds: float = 30.0

_TEMP_C_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*°C")
_AMD_ADAPTER_RE = re.compile(r"^(amdgpu|radeon)[-:]", re.IGNORECASE)
_CHIP_HEADER_RE = re.compile(r"^[a-z0-9_-]+-(pci|isa|platform|virtual)-", re.IGNORECASE)


def set_sensors_ttl(seconds: int) -> None:
    global _ttl_seconds
    _ttl_seconds = float(max(1, seconds))
    logger.debug("sensors TTL set to {}s", _ttl_seconds)


def _read_sysfs_thermal() -> float | None:
    """Average millidegree values from /sys/class/thermal thermal_zone* type x86_pkg_temp or cpu."""
    temps: list[float] = []
    for zone_path in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
        type_file = Path(zone_path) / "type"
        temp_file = Path(zone_path) / "temp"
        if not temp_file.is_file():
            continue
        try:
            zone_type = type_file.read_text().strip() if type_file.is_file() else ""
            raw = int(temp_file.read_text().strip())
            celsius = raw / 1000.0
            if zone_type in ("x86_pkg_temp", "cpu", "acpitz", "k10temp", "coretemp") or not zone_type:
                temps.append(celsius)
        except (OSError, ValueError) as exc:
            logger.debug("thermal zone {}: {}", zone_path, exc)
    if temps:
        return round(sum(temps) / len(temps), 1)
    return None


def _read_psutil_cpu() -> float | None:
    try:
        sensors = psutil.sensors_temperatures()
    except (AttributeError, OSError) as exc:
        logger.debug("psutil sensors_temperatures unavailable: {}", exc)
        return None
    if not sensors:
        return None
    candidates: list[float] = []
    for name, entries in sensors.items():
        for entry in entries:
            if entry.current is None:
                continue
            label = (entry.label or name).lower()
            if any(k in label for k in ("cpu", "core", "package", "tctl", "k10temp")):
                candidates.append(float(entry.current))
    if candidates:
        return round(sum(candidates) / len(candidates), 1)
    # Any sensor as last resort
    all_temps = [e.current for entries in sensors.values() for e in entries if e.current is not None]
    if all_temps:
        return round(sum(all_temps) / len(all_temps), 1)
    return None


def read_cpu_celsius() -> float | None:
    temp = _read_sysfs_thermal()
    if temp is not None:
        return temp
    return _read_psutil_cpu()


_STALE_EDGE_C = 40.0
_SKIP_LABEL_PARTS = ("crit", "hyst", "emergency")


def _hwmon_temp_celsius(hwmon_dir: Path, *, label: str = "temp1_input") -> float | None:
    """Read millidegree sysfs hwmon temp and return °C."""
    temp_file = hwmon_dir / label
    if not temp_file.is_file():
        return None
    try:
        millideg = int(temp_file.read_text().strip())
        if millideg <= 0:
            return None
        return round(millideg / 1000.0, 1)
    except (OSError, ValueError) as exc:
        logger.debug("hwmon {} {}: {}", hwmon_dir, label, exc)
        return None


def _amdgpu_hwmon_sensor_label(hwmon_dir: Path, sensor_id: str) -> str:
    label_file = hwmon_dir / f"{sensor_id}_label"
    if not label_file.is_file():
        return ""
    try:
        return label_file.read_text().strip().lower()
    except OSError:
        return ""


def _amdgpu_hwmon_candidates(hwmon_dir: Path) -> list[tuple[str, str, float]]:
    """All temp*_input readings with sysfs labels (sensor_id, label, °C)."""
    candidates: list[tuple[str, str, float]] = []
    for input_path in sorted(hwmon_dir.glob("temp*_input")):
        sensor_id = input_path.name[: -len("_input")]
        label = _amdgpu_hwmon_sensor_label(hwmon_dir, sensor_id)
        if any(part in label for part in _SKIP_LABEL_PARTS):
            logger.debug(
                "AMD GPU sysfs skip {} {} (label={!r})",
                hwmon_dir,
                input_path.name,
                label or "?",
            )
            continue
        temp = _hwmon_temp_celsius(hwmon_dir, label=input_path.name)
        if temp is None:
            continue
        candidates.append((sensor_id, label, temp))
    return candidates


def _select_amdgpu_hwmon_temp(
    candidates: list[tuple[str, str, float]],
    *,
    hwmon_dir: Path,
) -> float | None:
    """Pick junction when labeled; else max temp*_input, dropping stale 40°C edge."""
    if not candidates:
        return None

    for sensor_id, label, temp in candidates:
        logger.debug(
            "AMD GPU sysfs candidate {} {} label={!r}: {}°C",
            hwmon_dir,
            sensor_id,
            label or "?",
            temp,
        )

    junction_temps = [temp for _, label, temp in candidates if "junction" in label]
    if junction_temps:
        chosen = round(max(junction_temps), 1)
        logger.debug(
            "AMD GPU sysfs chose junction max {}°C from {} ({} candidates)",
            chosen,
            hwmon_dir,
            len(candidates),
        )
        return chosen

    temps = [temp for _, _, temp in candidates]
    if len(temps) >= 2 and max(temps) != min(temps):
        filtered = [t for t in temps if t != _STALE_EDGE_C]
        if filtered:
            temps = filtered
    chosen = round(max(temps), 1)
    logger.debug(
        "AMD GPU sysfs chose max {}°C from {} ({} candidates, no junction label)",
        chosen,
        hwmon_dir,
        len(candidates),
    )
    return chosen


def _hwmon_name(hwmon_dir: Path) -> str:
    name_file = hwmon_dir / "name"
    if not name_file.is_file():
        return ""
    try:
        return name_file.read_text().strip().lower()
    except OSError:
        return ""


def _is_amdgpu_hwmon(hwmon_dir: Path) -> bool:
    name = _hwmon_name(hwmon_dir)
    if name == "amdgpu":
        return True
    # DRM device hwmon under card*/device is the GPU on amdgpu systems.
    parts = hwmon_dir.parts
    if "drm" in parts and "device" in parts and "hwmon" in parts:
        return not name or name == "amdgpu"
    return False


def _iter_amdgpu_hwmon_dirs() -> list[Path]:
    """Unique amdgpu hwmon dirs: DRM card device first, then /sys/class/hwmon."""
    seen: set[str] = set()
    ordered: list[Path] = []
    for pattern in (
        "/sys/class/drm/card*/device/hwmon/hwmon*",
        "/sys/class/hwmon/hwmon*",
    ):
        for path_str in sorted(glob.glob(pattern)):
            hwmon = Path(path_str)
            key = str(hwmon.resolve())
            if key in seen:
                continue
            seen.add(key)
            if _is_amdgpu_hwmon(hwmon):
                ordered.append(hwmon)
    return ordered


def _amdgpu_sysfs_temp() -> float | None:
    """Read AMD GPU temp from amdgpu driver hwmon (preferred; no radeontop)."""
    per_hwmon: list[float] = []
    for hwmon in _iter_amdgpu_hwmon_dirs():
        candidates = _amdgpu_hwmon_candidates(hwmon)
        temp = _select_amdgpu_hwmon_temp(candidates, hwmon_dir=hwmon)
        if temp is not None:
            per_hwmon.append(temp)
            logger.debug(
                "AMD GPU sysfs hwmon {} (name={}): selected {}°C",
                hwmon,
                _hwmon_name(hwmon) or "?",
                temp,
            )
    if per_hwmon:
        chosen = round(max(per_hwmon), 1)
        logger.debug("AMD GPU sysfs final (max across hwmon): {}°C", chosen)
        return chosen
    return None


def _parse_sensors_amdgpu_temps(stdout: str) -> float | None:
    """Parse `sensors` text; return max °C from amdgpu/radeon adapter blocks."""
    temps: list[float] = []
    active = False
    for line in stdout.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _CHIP_HEADER_RE.match(stripped):
            active = bool(_AMD_ADAPTER_RE.match(stripped))
            continue
        if active:
            # First °C on the line is the reading; later matches are often thresholds in parentheses.
            match = _TEMP_C_RE.search(line)
            if match:
                temps.append(float(match.group(1)))
    if temps:
        return round(max(temps), 1)
    return None


def _amdgpu_lm_sensors_temp() -> float | None:
    """Fallback: lm_sensors `sensors` when amdgpu sysfs hwmon is missing."""
    sensors_bin = shutil.which("sensors")
    if not sensors_bin:
        logger.debug("AMD GPU: lm_sensors `sensors` not in PATH")
        return None
    try:
        proc = subprocess.run(
            [sensors_bin],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.debug("AMD GPU: sensors command failed: {}", exc)
        return None
    if proc.returncode != 0:
        logger.debug("AMD GPU: sensors exited {}: {}", proc.returncode, proc.stderr.strip())
        return None
    temp = _parse_sensors_amdgpu_temps(proc.stdout)
    if temp is not None:
        logger.debug("AMD GPU temp from lm_sensors `sensors`: {}°C", temp)
    return temp


def _amdgpu_temp() -> float | None:
    """AMD GPU temperature: sysfs hwmon first, then lm_sensors; not radeontop."""
    temp = _amdgpu_sysfs_temp()
    if temp is not None:
        logger.debug("AMD GPU temp source: amdgpu sysfs hwmon ({}°C)", temp)
        return temp
    temp = _amdgpu_lm_sensors_temp()
    if temp is not None:
        return temp
    logger.debug("AMD GPU temp unavailable (no sysfs hwmon or sensors amdgpu block)")
    return None


def _nvidia_gpu_temp() -> float | None:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if out.returncode != 0:
            logger.debug("nvidia-smi failed: {}", out.stderr.strip())
            return None
        lines = [ln.strip() for ln in out.stdout.strip().splitlines() if ln.strip()]
        if not lines:
            return None
        temps = [float(ln) for ln in lines]
        temp = round(max(temps), 1)
        logger.debug("GPU temp from nvidia-smi: {}°C", temp)
        return temp
    except (subprocess.TimeoutExpired, ValueError, OSError) as exc:
        logger.warning("nvidia-smi GPU temp read failed: {}", exc)
        return None


def _psutil_gpu_temp() -> tuple[float | None, str | None]:
    try:
        sensors = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None, None
    for name, entries in sensors.items():
        lname = name.lower()
        vendor: str | None = None
        if "nvidia" in lname:
            vendor = "nvidia"
        elif "amdgpu" in lname or "radeon" in lname:
            vendor = "amd"
        elif "gpu" in lname:
            vendor = None
        else:
            continue
        vals = [e.current for e in entries if e.current is not None]
        if vals:
            temp = round(max(vals), 1)
            logger.debug("GPU temp from psutil {}: {}°C", name, temp)
            return temp, vendor
    return None, None


def read_gpu_celsius() -> tuple[float | None, str | None]:
    """Return (celsius, vendor) where vendor is ``nvidia`` or ``amd`` when detected."""
    temp = _nvidia_gpu_temp()
    if temp is not None:
        return temp, "nvidia"
    temp = _amdgpu_temp()
    if temp is not None:
        return temp, "amd"
    temp, vendor = _psutil_gpu_temp()
    return temp, vendor


def read_temps() -> dict:
    cpu = read_cpu_celsius()
    gpu, gpu_vendor = read_gpu_celsius()
    return {
        "cpu_c": cpu,
        "gpu_c": gpu,
        "gpu_vendor": gpu_vendor,
        "cpu_available": cpu is not None,
        "gpu_available": gpu is not None,
    }


def read_temps_cached() -> dict:
    """Return cached sensor readings when younger than TTL; otherwise read hardware."""
    global _cache, _cache_at

    now = monotonic()
    if _cache is not None and (now - _cache_at) < _ttl_seconds:
        logger.debug("sensors cache hit (age {:.1f}s / ttl {}s)", now - _cache_at, _ttl_seconds)
        return dict(_cache)

    data = read_temps()
    _cache = data
    _cache_at = now
    return data


def temps_to_dict(data: dict, *, refresh_seconds: int | None = None) -> dict:
    payload = {
        **data,
        "updated_at": datetime.now(UTC).isoformat(),
    }
    if refresh_seconds is not None:
        payload["refresh_seconds"] = refresh_seconds
    return payload
