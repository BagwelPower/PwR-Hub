"""Derleme sunucusunda FPS ölçümünü uçtan uca dener (bilgi amaçlı).

Direct3D ile çizilen küçük, hareketli bir Qt Quick penceresi açar ve:
  1. PresentMon'u doğrudan çalıştırıp çıktısını dosyaya yazdırır (aracın
     kendisi kare görüyor mu?),
  2. PwR Hub'ın FPS okuyucusunu bu sürece yöneltir (bizim okuma yolumuz
     çalışıyor mu?).
"""

import logging
import os
import subprocess
import sys
import time

os.environ.setdefault("QSG_INFO", "1")   # Qt Quick hangi grafik arayüzünü kullanıyor?

from PySide6.QtCore import QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402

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
temp = os.environ.get("RUNNER_TEMP", ".")

if len(sys.argv) > 2 and sys.argv[1] == "etl":
    # Kaydedilmiş bir izleme dosyasını PresentMon'dan geçirip PwR Hub'ın
    # okuyucusuyla çözümler: gerçek PresentMon çıktısının biçimi doğru okunuyor mu?
    tool = subprocess.Popen([str(fps.bundled_exe()), "--etl_file", sys.argv[2], "--output_stdout",
                             "--session_name", "PwRHubEtl", "--stop_existing_session"],
                            stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    collector = fps.FrameCollector()
    fps.parse_lines(tool.stdout, collector)
    print("PresentMon çıkış kodu:", tool.wait(timeout=120))
    pids = list(collector._frames)
    print("kare çizen süreçler:", {pid: len(frames) for pid, frames in collector._frames.items()})
    for pid in pids:
        print(pid, fps.summarize(list(collector._frames[pid])))
    sys.exit(0 if pids else 1)

app = QGuiApplication(sys.argv)
path = os.path.join(temp, "fps_check.qml")
with open(path, "wb") as handle:
    handle.write(QML)
view = QQuickView()
view.setSource(QUrl.fromLocalFile(path))
view.show()

mode = sys.argv[1] if len(sys.argv) > 1 else "reader"
if mode == "file":
    out = os.path.join(temp, "presentmon.csv")
    tool = subprocess.Popen([str(fps.bundled_exe()), "--output_file", out, "--session_name", "PwRHubCheck",
                             "--stop_existing_session", "--timed", "8", "--terminate_after_timed"])
    QTimer.singleShot(12000, app.quit)
    app.exec()
    print("PresentMon çıkış kodu:", tool.wait(timeout=30))
    try:
        with open(out, encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError as exc:
        print("çıktı dosyası yok:", exc)
        sys.exit(0)
    print("satır sayısı:", len(lines))
    print("başlık:", lines[0] if lines else "-")
    apps = {}
    for line in lines[1:]:
        name = line.split(",")[0]
        apps[name] = apps.get(name, 0) + 1
    print("uygulamalar:", apps, "bu süreç:", os.getpid())
    for line in lines[1:4]:
        print("örnek:", line)
    sys.exit(0)

reader = fps.FpsReader()
print("izin:", fps.has_permission(), "kullanılabilir:", reader.available)
reader.start()
results = []


def measure():
    stats = reader.take({os.getpid()})
    results.append(stats)
    print("ölçüm:", stats)


timer = QTimer()
timer.timeout.connect(measure)
timer.start(3000)
QTimer.singleShot(16000, app.quit)
app.exec()
reader.stop()
print("sonuç:", "FPS ölçüldü" if any(results) else "kare görülmedi")
