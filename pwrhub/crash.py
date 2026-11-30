"""Beklenmeyen hatalar: günlüğe yazar ve kullanıcıya sade bir pencereyle bildirir.

Arayüzde bir hata olursa uygulama kapanmaz; kullanıcıya ne olduğu söylenir ve
ayrıntıların yazıldığı günlük klasörü tek tıkla açılabilir.
"""

from __future__ import annotations

import logging
import sys
import threading
import time

log = logging.getLogger("pwrhub")

# Aynı hata art arda oluşursa kullanıcı pencere yağmuruna tutulmasın.
_MIN_GAP = 30.0
_state = {"last": float("-inf"), "showing": False}


def _notify(text: str) -> None:
    """Kullanıcıya pencere gösterir (yalnızca arayüz iş parçacığından)."""
    from PySide6.QtCore import QThread, QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication.instance()
    if app is None or QThread.currentThread() is not app.thread():
        return
    now = time.monotonic()
    if _state["showing"] or now - _state["last"] < _MIN_GAP:
        return
    _state["showing"] = True
    _state["last"] = now
    try:
        from pwrhub import config

        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("PwR Hub: beklenmeyen hata")
        box.setText("Beklenmeyen bir hata oluştu. PwR Hub çalışmaya devam ediyor.")
        box.setInformativeText(
            "Ayrıntılar günlük dosyasına (pwrhub.log) yazıldı. Sorun tekrarlanırsa bu dosyayı "
            "GitHub sayfasındaki Issues bölümüne ekleyebilirsin.\n\n" + text)
        open_btn = box.addButton("Günlük klasörünü aç", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
        box.exec()
        if box.clickedButton() is open_btn:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(config.data_dir())))
    finally:
        _state["showing"] = False


def handle(kind, value, trace) -> None:
    if issubclass(kind, KeyboardInterrupt):
        sys.__excepthook__(kind, value, trace)
        return
    log.critical("Beklenmeyen hata", exc_info=(kind, value, trace))
    text = f"{kind.__name__}: {value}"
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication

        if QApplication.instance() is not None:
            # Pencere, hatayı veren işlemin (ör. bir çizim) ortasında değil,
            # o işlem bittikten hemen sonra açılır.
            QTimer.singleShot(0, lambda: _safe_notify(text))
            return
    except Exception:
        pass
    _safe_notify(text)


def _safe_notify(text: str) -> None:
    try:
        _notify(text)
    except Exception:   # bildirim penceresi de hata verirse en azından günlükte kalsın
        log.exception("Hata penceresi gösterilemedi")


def install() -> None:
    sys.excepthook = handle
    threading.excepthook = lambda args: log.critical(
        "İş parçacığında beklenmeyen hata (%s)", args.thread.name if args.thread else "?",
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
