"""Arka plan işleri için yardımcı: uzun sürebilecek bir işi arayüzü
bekletmeden çalıştırır ve sonucunu arayüz iş parçacığına sinyalle iletir.

Qt'nin QThread'i yerine Python'un "daemon" iş parçacığı kullanılır: uygulama
kapanırken iş hâlâ sürüyorsa (ör. uykudaki bir disk ya da yanıt vermeyen
ağ) çıkış beklemez ve çökme olmaz; iş parçacığı süreçle birlikte sonlanır.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)


class ProgressJob(QObject):
    """BackgroundJob gibi; iş ayrıca ilerleme bildirir. `job(report)` çağrılır,
    `report(yüzde)` her çağrıldığında `progress` sinyali gönderilir."""

    progress = Signal(int)
    done = Signal(object)

    def __init__(self, job: Callable[[Callable[[int], None]], Any], name: str, parent: QObject | None = None):
        super().__init__(parent)
        self._job = job
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def _emit(self, signal, value) -> None:
        try:
            signal.emit(value)
        except RuntimeError:
            pass   # pencere bu arada kapatıldı

    def _run(self) -> None:
        result = None
        try:
            result = self._job(lambda percent: self._emit(self.progress, percent))
        except Exception:
            log.exception("Arka plan işi başarısız: %s", self._thread.name)
        self._emit(self.done, result)


class BackgroundJob(QObject):
    """`job` işlevini arka planda çalıştırır; bitince `done(sonuç)` sinyali verir.

    İş hata verirse hata günlüğe yazılır ve `done(None)` gönderilir; böylece
    arayüz hiçbir zaman "işlem sürüyor" durumunda takılı kalmaz.
    """

    done = Signal(object)

    def __init__(self, job: Callable[[], Any], name: str, parent: QObject | None = None):
        super().__init__(parent)
        self._job = job
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def is_running(self) -> bool:
        return self._thread.is_alive()

    def wait(self, msec: int) -> bool:
        """En fazla `msec` milisaniye bekler; iş bittiyse True."""
        if self._thread.ident is not None:
            self._thread.join(msec / 1000)
        return not self._thread.is_alive()

    def _run(self) -> None:
        result = None
        try:
            result = self._job()
        except Exception:
            log.exception("Arka plan işi başarısız: %s", self._thread.name)
        try:
            self.done.emit(result)
        except RuntimeError:
            pass   # pencere bu arada kapatıldı; sonucu bekleyen kalmadı
