"""Poll quotes/temps in background threads; emit Qt signals for UI updates."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ticker.config import get_config
from ticker.services.quotes import fetch_quotes_cached, quote_snapshot_to_dict
from ticker.services.sensors import read_temps_cached, temps_to_dict


class DataPoller(QObject):
    quotes_ready = pyqtSignal(dict)
    quotes_error = pyqtSignal(str)
    temps_ready = pyqtSignal(dict, object, object)  # payload, cpu_delta, gpu_delta

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ticker-data")
        self._prev_cpu: float | None = None
        self._prev_gpu: float | None = None
        self._quotes_timer = QTimer(self)
        self._quotes_timer.timeout.connect(self._schedule_quotes)
        self._temps_timer = QTimer(self)
        self._temps_timer.timeout.connect(self._poll_temps)

    def start(self) -> None:
        cfg = get_config()
        from ticker.services.quotes import set_daily_quotes_ttl, set_quotes_ttl
        from ticker.services.sensors import set_sensors_ttl

        set_quotes_ttl(cfg.refresh.quotes)
        set_daily_quotes_ttl(cfg.refresh.quotes_daily)
        set_sensors_ttl(cfg.refresh.sensors)

        self._schedule_quotes()
        self._poll_temps()
        self._quotes_timer.start(max(1000, cfg.refresh.quotes * 1000))
        self._temps_timer.start(max(1000, cfg.refresh.sensors * 1000))

    def stop(self) -> None:
        self._quotes_timer.stop()
        self._temps_timer.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _schedule_quotes(self) -> None:
        future = self._executor.submit(self._fetch_quotes_blocking)
        future.add_done_callback(self._on_quotes_done)

    @staticmethod
    def _fetch_quotes_blocking() -> dict[str, Any]:
        cfg = get_config()
        snapshot = asyncio.run(fetch_quotes_cached())
        return quote_snapshot_to_dict(
            snapshot,
            refresh_seconds=cfg.refresh.quotes,
            daily_refresh_seconds=cfg.refresh.quotes_daily,
        )

    def _on_quotes_done(self, future: object) -> None:
        try:
            payload = future.result()  # type: ignore[union-attr]
        except Exception as exc:  # noqa: BLE001
            self.quotes_error.emit(str(exc))
            return
        if payload.get("errors"):
            self.quotes_error.emit("; ".join(str(e) for e in payload["errors"]))
        self.quotes_ready.emit(payload)

    def _poll_temps(self) -> None:
        cfg = get_config()
        try:
            data = read_temps_cached()
            payload = temps_to_dict(data, refresh_seconds=cfg.refresh.sensors)
        except Exception as exc:  # noqa: BLE001
            self.temps_ready.emit(
                {
                    "cpu_c": None,
                    "gpu_c": None,
                    "errors": [str(exc)],
                },
                None,
                None,
            )
            return

        cpu = payload.get("cpu_c")
        gpu = payload.get("gpu_c")
        cpu_delta = (
            cpu - self._prev_cpu
            if self._prev_cpu is not None and cpu is not None
            else None
        )
        gpu_delta = (
            gpu - self._prev_gpu
            if self._prev_gpu is not None and gpu is not None
            else None
        )
        self._prev_cpu = cpu if cpu is not None else self._prev_cpu
        self._prev_gpu = gpu if gpu is not None else self._prev_gpu
        self.temps_ready.emit(payload, cpu_delta, gpu_delta)
