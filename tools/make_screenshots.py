"""README'deki ekran görüntülerini yeniden üretir (uydurma oyun adları ve verilerle).

Kullanım (proje klasöründe):
    python tools/make_screenshots.py

Gerçek bilgisayar bilgisi görünmesin diye sistem bilgisi, anlık kullanım ve
program listesi sahte değerlerle doldurulur. Çıktı: docs/screenshots/*.png
"""

from __future__ import annotations

import math
import os
import random
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["PWRHUB_DATA_DIR"] = tempfile.mkdtemp(prefix="pwrhub-ekran-")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pwrhub import fps, i18n, optimizer, sysinfo  # noqa: E402
from pwrhub.db import Database  # noqa: E402
from pwrhub.models import Game, Sample  # noqa: E402
from pwrhub.procscan import ProcessScanner, SystemReader, SystemUsage  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
GB = 1024 ** 3
NOW = datetime.now().replace(second=0, microsecond=0)

# (kaynak, ad, oynama saati, mağazanın kaydı saat)
GAMES = [
    ("steam", "Gölge Rıhtımı", 64, 310), ("steam", "Kızıl Yörünge", 22, 0), ("steam", "Son Kervan", 9, 45),
    ("epic", "Buzul Çağı Taktik", 14, 0), ("gog", "Eski Kale Masalları", 6, 0),
    ("xbox", "Gökyüzü Yarışçısı", 11, 0), ("riot", "Taktik Nişancı", 38, 0),
    ("rockstar", "Şehir Efsanesi", 17, 0), ("ea", "Yıldız Seferi", 3, 0),
    ("battlenet", "Zindan Ustaları", 8, 0), ("manual", "Bağımsız Bulmaca", 2, 0),
]


def fake_system() -> None:
    sysinfo.collect = lambda: sysinfo.SystemInfo(
        cpu="AMD Ryzen 7 5800X 8-Core Processor", cores=8, threads=16, memory=32 * GB,
        gpus=[sysinfo.Gpu("NVIDIA GeForce RTX 3070", 8 * GB)], os="Windows 11 Pro (24H2)",
        disks=[sysinfo.Disk("C:\\", 1000 * GB, 120 * GB), sysinfo.Disk("D:\\", 2000 * GB, 150 * GB)])
    SystemReader.read = lambda self: SystemUsage(
        cpu=18, mem=46, disk=3, mem_total=32 * GB, gpu=7, gpu_mem=21, gpu_mem_used=int(1.7 * GB),
        gpu_mem_total=8 * GB, gpu_temp=44, cpu_temp=52)
    ProcessScanner.scan = lambda self, detailed=False: []
    programs = [("chrome.exe", 4.2, 2.1), ("discord.exe", 1.1, 0.6), ("spotify.exe", 0.6, 0.35),
                ("onedrive.exe", 0.3, 0.2), ("msmpeng.exe", 0.9, 0.25), ("explorer.exe", 0.2, 0.15)]
    optimizer.top_programs = lambda procs, total, game_pids, limit=8: [
        optimizer.ProgramUsage(name, optimizer.friendly_name(name) if hasattr(optimizer, "friendly_name")
                               else name, cpu, int(gb * GB), gb / 32 * 100, [1],
                               name not in ("msmpeng.exe", "explorer.exe"))
        for name, cpu, gb in programs]
    fps.bundled_exe = lambda: Path("PresentMon.exe")
    fps.has_permission = lambda: True


def fill(db: Database) -> dict[str, int]:
    rng = random.Random(7)
    by_source: dict[str, list[Game]] = {}
    for index, (source, name, _hours, store_hours) in enumerate(GAMES):
        by_source.setdefault(source, []).append(Game(
            source=source, source_id=str(index), name=name, install_dir=f"C:\\Oyunlar\\{index}",
            launch_uri="steam://x" if source != "manual" else "",
            exe_path="C:\\Oyunlar\\x.exe" if source == "manual" else "",
            platform_seconds=store_hours * 3600))
    for source, games in by_source.items():
        db.sync_source(source, games) if source != "manual" else db.sync_manual(games)
    ids = {g.name: g.id for g in db.list_games()}
    for source, name, hours, _store_hours in GAMES:
        remaining = hours * 3600
        day = rng.randint(1, 5)
        while remaining > 0:
            length = min(remaining, rng.randint(40, 150) * 60)
            start = NOW - timedelta(days=day % 60, hours=rng.randint(3, 9), minutes=rng.randint(0, 59))
            sid = db.start_session(ids[name], start)
            db.touch_session(sid, start + timedelta(seconds=length))
            db.set_session_score(sid, rng.choice([12, 18, 24, 31, 38, 22, 15, 45]))
            remaining -= length
            day += rng.randint(2, 5)
    db.set_favorite(ids["Gölge Rıhtımı"], True)
    db.set_favorite(ids["Taktik Nişancı"], True)
    return ids


def report_session(db: Database, game_id: int) -> int:
    start = NOW - timedelta(minutes=95)
    sid = db.start_session(game_id, start)
    db.touch_session(sid, start + timedelta(minutes=78))
    samples = []
    for i in range(312):
        t = start + timedelta(seconds=15 * i)
        spike = 140 <= i <= 146
        mem = 71 + 6 * math.sin(i / 40) + (24 if spike else 0)
        samples.append(Sample(
            ts=t, cpu=48 + 14 * math.sin(i / 11), mem=min(mem, 97), disk=6 + (35 if spike else 0),
            game_cpu=34, game_mem=38, game_disk=2, top_cpu_name="chrome.exe", top_cpu=6,
            top_mem_name="chrome.exe", top_mem=31 if spike else 14, top_disk_name="msmpeng.exe", top_disk=12,
            cpu_core=71 + 12 * math.sin(i / 7), gpu=86 + 9 * math.sin(i / 9), game_gpu=82,
            gpu_mem=64, game_gpu_mem=58, gpu_temp=71 + 4 * math.sin(i / 30), cpu_temp=None,
            fps=(118 + 12 * math.sin(i / 6)) * (0.45 if spike else 1), fps_low=(92 + 6 * math.sin(i / 8)) * (0.3 if spike else 1),
            frame_spikes=4 if spike else 0))
    db.add_samples([(sid, s) for s in samples])
    from pwrhub import report
    db.set_session_score(sid, report.analyze(samples, "x").score)
    return sid


def main() -> None:
    language = sys.argv[1] if len(sys.argv) > 1 else "tr"
    i18n.set_language(language)
    fake_system()
    from pwrhub.ui import style
    from pwrhub.ui.game_dialog import GameDialog
    from pwrhub.ui.library_dialogs import GameOptionsDialog
    from pwrhub.ui.main_window import MainWindow
    from pwrhub.ui.settings_dialog import SettingsDialog

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(style.STYLESHEET)
    MainWindow.start_scan = lambda self: None
    MainWindow.start_monitor = lambda self: None
    MainWindow.setup_tray = lambda self: None
    MainWindow.check_for_updates = lambda self, manual=False: None
    db_path = Path(os.environ["PWRHUB_DATA_DIR"]) / "ekran.db"
    db = Database(db_path)
    ids = fill(db)
    sid = report_session(db, ids["Gölge Rıhtımı"])
    OUT.mkdir(parents=True, exist_ok=True)

    def shot(widget, name, size):
        widget.resize(*size)
        widget.show()
        for _ in range(5):
            app.processEvents()
        widget.grab().save(str(OUT / name))
        print("kaydedildi:", name)

    window = MainWindow(db, db_path)
    window.reload_games()
    if language == "en":
        shot(window, "english.png", (1180, 760))
        return
    shot(window, "kutuphane.png", (1180, 760))
    window._show_page(1)
    shot(window, "istatistikler.png", (1180, 760))
    window._show_page(2)
    window._optimize.wait_for_info() if hasattr(window, "_optimize") else None
    QTimer.singleShot(0, lambda: None)
    for _ in range(20):
        app.processEvents()
    page = window.findChild(type(window._pages.widget(2)))
    page.wait_for_info()
    for _ in range(5):
        app.processEvents()
    page.refresh()
    shot(window, "optimizasyon.png", (1180, 1000))
    window._show_page(0)

    game = db.get_game(ids["Gölge Rıhtımı"])
    dialog = GameDialog(db, game, sid)
    shot(dialog, "performans-raporu.png", (980, 1120))
    dialog = GameDialog(db, game)
    dialog._tabs.setCurrentIndex(0)
    shot(dialog, "genel-bakis.png", (980, 860))
    shot(SettingsDialog(db), "ayarlar.png", (640, 1250))
    shot(GameOptionsDialog(db.get_game(ids["Bağımsız Bulmaca"])), "oyun-ayarlari.png", (600, 520))


if __name__ == "__main__":
    main()
