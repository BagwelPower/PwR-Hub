"""Derleme sunucusunda FPS ölçümünü uçtan uca dener (bilgi amaçlı).

Direct3D ile çizilen küçük, hareketli bir Qt Quick penceresi açar, PwR Hub'ın
FPS okuyucusunu bu sürece yöneltir ve ölçülen değerleri yazar.
"""

import logging
import os
import sys
import time

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pwrhub import fps  # noqa: E402

QML = b"""
import QtQuick
Rectangle {
    width: 320; height: 200; color: "#101820"
    Rectangle {
        width: 60; height: 60; color: "#3987e5"; y: 70
        NumberAnimation on x { from: 0; to: 260; duration: 900; loops: Animation.Infinite }
    }
}
"""

logging.basicConfig(level=logging.INFO, format="%(message)s")
app = QGuiApplication(sys.argv)
reader = fps.FpsReader()
print("izin:", fps.has_permission(), "kullanılabilir:", reader.available)
reader.start()
time.sleep(2)   # PresentMon'un izleme oturumunu açması için

path = os.path.join(os.environ.get("RUNNER_TEMP", "."), "fps_check.qml")
with open(path, "wb") as handle:
    handle.write(QML)
view = QQuickView()
view.setSource(QUrl.fromLocalFile(path))
view.show()

results = []


def measure():
    stats = reader.take({os.getpid()})
    results.append(stats)
    print("ölçüm:", stats)


timer = QTimer()
timer.timeout.connect(measure)
timer.start(3000)
QTimer.singleShot(13000, app.quit)
app.exec()
reader.stop()
measured = [r for r in results if r]
print("sonuç:", "FPS ölçüldü" if measured else "kare görülmedi")
