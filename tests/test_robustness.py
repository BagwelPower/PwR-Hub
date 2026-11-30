"""Sağlamlık: yedekler, bozuk veritabanından kurtarma, tek kopya, hata penceresi."""

import os
import sqlite3
import sys
import time
from datetime import date, timedelta

import pytest

from pwrhub import backup
from pwrhub.db import Database
from pwrhub.models import SOURCE_STEAM, Game

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def seeded_db(path, name="Hades"):
    db = Database(path)
    db.sync_source(SOURCE_STEAM, [Game(source=SOURCE_STEAM, source_id="1", name=name)])
    db.close()


def test_daily_backup_and_rotation(tmp_path):
    path = tmp_path / "pwrhub.db"
    seeded_db(path)
    day = date(2026, 11, 1)
    assert backup.backup_if_due(path, day) is True
    assert backup.backup_if_due(path, day) is False          # aynı gün ikinci kez alınmaz
    for i in range(1, 8):
        backup.backup_if_due(path, day + timedelta(days=i))
    names = [p.name for p in backup.list_backups(path)]
    assert len(names) == backup.KEEP and names[0] == "pwrhub-2026-11-08.db"
    copy = sqlite3.connect(backup.list_backups(path)[0])
    assert copy.execute("SELECT name FROM games").fetchone()[0] == "Hades"
    copy.close()


def test_backup_of_missing_db_is_skipped(tmp_path):
    assert backup.backup_if_due(tmp_path / "yok.db") is False


def test_corrupt_database_is_restored_from_backup(tmp_path):
    path = tmp_path / "pwrhub.db"
    seeded_db(path, "Yedekteki Oyun")
    backup.make_backup(path, date(2026, 11, 3))
    path.write_bytes(b"bu bir veritabani degil" * 100)        # dosya bozuldu

    db, note = backup.open_database(path)
    assert [g.name for g in db.list_games()] == ["Yedekteki Oyun"]
    assert "2026-11-03" in note and "bozuk" in note
    db.close()
    assert list(tmp_path.glob("pwrhub-bozuk-*.db"))            # bozuk dosya silinmedi


def test_corrupt_database_without_backup_starts_fresh(tmp_path):
    path = tmp_path / "pwrhub.db"
    path.write_bytes(b"\x00" * 4096 + b"bozuk")
    db, note = backup.open_database(path)
    assert db.list_games() == [] and "yedek bulunamadı" in note
    db.close()


def test_healthy_database_opens_silently(tmp_path):
    path = tmp_path / "pwrhub.db"
    seeded_db(path)
    db, note = backup.open_database(path)
    assert note == "" and len(db.list_games()) == 1
    db.close()


def test_second_instance_brings_first_to_front(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from pwrhub import single_instance

    monkeypatch.setenv("PWRHUB_DATA_DIR", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    assert single_instance.send_to_running(timeout_ms=200) is False   # kimse dinlemiyor
    server = single_instance.InstanceServer()
    assert server.listening
    received = []
    server.message.connect(received.append)
    # İkinci kopya gerçekte ayrı bir süreçtir; aynısını yapıyoruz.
    import subprocess
    script = ("from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]); "
              "from pwrhub import single_instance; print(single_instance.send_to_running())")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    second = subprocess.Popen([sys.executable, "-c", script], cwd=root, stdout=subprocess.PIPE,
                              text=True, env=dict(os.environ, PWRHUB_DATA_DIR=str(tmp_path)))
    deadline = time.monotonic() + 15
    while (second.poll() is None or not received) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert second.stdout.read().strip() == "True"
    assert received == ["show"]
    server.close()
    server.deleteLater()
    app.processEvents()


def test_crash_handler_logs_and_notifies_once(monkeypatch, caplog):
    from pwrhub import crash

    shown = []
    monkeypatch.setattr(crash, "_notify", lambda text: shown.append(text))
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    crash.attach_ui()
    try:
        raise ValueError("deneme hatası")
    except ValueError:
        crash.handle(*sys.exc_info())
    assert shown == []                               # hatanın ortasında değil...
    QApplication.processEvents()                     # ...hemen ardından gösterilir
    assert "deneme hatası" in caplog.text and shown == ["ValueError: deneme hatası"]

    import threading
    worker = threading.Thread(target=lambda: crash.handle(*_raise_and_catch()), name="isci")
    worker.start()
    worker.join()
    QApplication.processEvents()                     # iş parçacığındaki hata da arayüze ulaşır
    assert shown[-1] == "KeyError: 'x'"


def test_crash_dialog_is_rate_limited(monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox

    from pwrhub import crash

    QApplication.instance() or QApplication([])
    opened = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: opened.append(self.text()) or 0)
    monkeypatch.setitem(crash._state, "last", 0.0)
    crash._notify("A: 1")
    crash._notify("B: 2")                                       # hemen ardından: gösterilmez
    assert len(opened) == 1 and "PwR Hub çalışmaya devam ediyor" in opened[0]


@pytest.mark.parametrize("flag", ["--selftest"])
def test_app_main_starts_and_quits(tmp_path, monkeypatch, flag):
    """Uygulamanın giriş noktası baştan sona çalışır ve temiz kapanır."""
    import subprocess

    env = dict(os.environ, PWRHUB_DATA_DIR=str(tmp_path), QT_QPA_PLATFORM="offscreen")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    done = subprocess.run([sys.executable, "-m", "pwrhub", flag], cwd=root, env=env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    assert (tmp_path / "pwrhub.db").exists()
    assert list((tmp_path / "yedekler").glob("pwrhub-*.db"))   # ilk açılışta yedek alındı


def test_locked_database_is_not_treated_as_corrupt(tmp_path, monkeypatch):
    path = tmp_path / "pwrhub.db"
    seeded_db(path)
    backup.make_backup(path, date(2026, 11, 1))
    original = path.read_bytes()

    def locked(_path):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(backup, "Database", locked)
    with pytest.raises(backup.DatabaseUnavailable, match="açılamıyor"):
        backup.open_database(path)
    assert path.read_bytes() == original                       # dosyaya dokunulmadı
    assert not list(tmp_path.glob("pwrhub-bozuk-*"))


def test_unhealthy_copy_is_not_kept_and_old_backups_survive(tmp_path, monkeypatch):
    path = tmp_path / "pwrhub.db"
    seeded_db(path)
    for day in range(1, 6):
        backup.make_backup(path, date(2026, 11, day))
    monkeypatch.setattr(backup, "_is_healthy", lambda p: False)
    assert backup.make_backup(path, date(2026, 11, 6)) is None
    names = [p.name for p in backup.list_backups(path)]
    assert names[0] == "pwrhub-2026-11-05.db" and len(names) == 5   # hiçbiri silinmedi
    assert not list(backup.backups_dir(path).glob("*.tmp"))


def test_broken_newest_backup_is_skipped(tmp_path):
    path = tmp_path / "pwrhub.db"
    seeded_db(path, "Eski ama sağlam")
    backup.make_backup(path, date(2026, 11, 1))
    seeded_db(path, "Yeni")
    newest = backup.make_backup(path, date(2026, 11, 2))
    newest.write_bytes(b"bozuk yedek")
    path.write_bytes(b"bozuk ana dosya")
    db, note = backup.open_database(path)
    assert {g.name for g in db.list_games()} == {"Eski ama sağlam"} and "2026-11-01" in note
    db.close()


def test_unresponsive_first_instance_is_reported(tmp_path, monkeypatch):
    """İlk kopya bağlantıyı kabul edip yanıt vermezse ikinci kopya False almalı."""
    import subprocess

    from PySide6.QtNetwork import QLocalServer
    from PySide6.QtWidgets import QApplication

    from pwrhub import single_instance

    monkeypatch.setenv("PWRHUB_DATA_DIR", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    silent = QLocalServer()                          # yanıt vermeyen "takılmış" ilk kopya
    assert silent.listen(single_instance.channel_name())
    script = ("from PySide6.QtCore import QCoreApplication; app = QCoreApplication([]); "
              "from pwrhub import single_instance; print(single_instance.send_to_running(timeout_ms=300))")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    second = subprocess.Popen([sys.executable, "-c", script], cwd=root, stdout=subprocess.PIPE, text=True,
                              env=dict(os.environ, PWRHUB_DATA_DIR=str(tmp_path)))
    deadline = time.monotonic() + 15
    while second.poll() is None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert second.stdout.read().strip() == "False"
    silent.close()


def test_failed_backup_leaves_no_temp_file(tmp_path, monkeypatch):
    path = tmp_path / "pwrhub.db"
    seeded_db(path)
    (backup.backups_dir(path) / "pwrhub-2026-10-01.tmp").write_bytes(b"eski yarim")

    class FailingConnection:
        def __init__(self, real):
            self._real = real

        def backup(self, dest):
            raise sqlite3.OperationalError("disk dolu")

        def close(self):
            self._real.close()

    real_connect = sqlite3.connect
    calls = []

    def fake_connect(name, *a, **k):
        conn = real_connect(name, *a, **k)
        calls.append(name)
        return FailingConnection(conn) if len(calls) == 1 else conn

    monkeypatch.setattr(backup.sqlite3, "connect", fake_connect)
    assert backup.backup_if_due(path, date(2026, 11, 2)) is False
    assert not list(backup.backups_dir(path).glob("*.tmp"))


def test_unexpected_error_during_recovery_puts_file_back(tmp_path, monkeypatch):
    path = tmp_path / "pwrhub.db"
    path.write_bytes(b"bozuk")

    def broken_listing(_path):
        raise PermissionError("yedekler klasörüne erişilemiyor")

    monkeypatch.setattr(backup, "list_backups", broken_listing)
    with pytest.raises(backup.DatabaseUnavailable, match="kurtarılamadı"):
        backup.open_database(path)
    assert path.read_bytes() == b"bozuk"                        # dosya yerine kondu
    assert not list(tmp_path.glob("pwrhub-bozuk-*"))           # sonraki açılışta yeniden denenecek


def test_backups_are_single_files(tmp_path):
    path = tmp_path / "pwrhub.db"
    seeded_db(path)
    target = backup.make_backup(path, date(2026, 11, 1))
    conn = sqlite3.connect(target)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    conn.close()
    assert not list(backup.backups_dir(path).glob("*-wal"))


def test_failed_fresh_database_leaves_no_side_files(tmp_path, monkeypatch):
    path = tmp_path / "pwrhub.db"
    path.write_bytes(b"bozuk")
    real_database = backup.Database
    calls = []

    def failing_database(p):
        calls.append(p)
        if len(calls) == 1:
            return real_database(p)          # ilk deneme: bozuk dosya -> DatabaseError
        Path(str(p) + "-wal").write_bytes(b"yarim")
        raise sqlite3.OperationalError("database or disk is full")

    from pathlib import Path
    monkeypatch.setattr(backup, "Database", failing_database)
    with pytest.raises(backup.DatabaseUnavailable):
        backup.open_database(path)
    assert path.read_bytes() == b"bozuk"
    assert not Path(str(path) + "-wal").exists() and not Path(str(path) + "-shm").exists()


def test_first_error_right_after_boot_is_shown(monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox

    from pwrhub import crash

    QApplication.instance() or QApplication([])
    opened = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: opened.append(1) or 0)
    monkeypatch.setitem(crash._state, "last", float("-inf"))
    monkeypatch.setattr(crash.time, "monotonic", lambda: 5.0)   # bilgisayar 5 sn önce açılmış
    crash._notify("A: 1")
    assert opened == [1]


def test_new_backup_survives_clock_going_backwards(tmp_path):
    import os as _os

    path = tmp_path / "pwrhub.db"
    seeded_db(path)
    for day in range(1, 6):
        made = backup.make_backup(path, date(2026, 11, day))
        _os.utime(made, (1_700_000_000 + day, 1_700_000_000 + day))   # eski yazılma zamanları
    fresh = backup.make_backup(path, date(2009, 1, 1))                  # saat sıfırlandı
    assert fresh.exists() and backup.list_backups(path)[0] == fresh
    assert len(backup.list_backups(path)) == backup.KEEP


def _raise_and_catch():
    try:
        {}["x"]
    except KeyError:
        return sys.exc_info()


def test_thread_systemexit_is_not_an_error(monkeypatch, caplog):
    import threading

    from pwrhub import crash

    shown = []
    monkeypatch.setattr(crash, "_report", lambda text: shown.append(text))
    crash.install()
    worker = threading.Thread(target=lambda: (_ for _ in ()).throw(SystemExit(0)), name="cikis")
    worker.start()
    worker.join()
    assert shown == [] and "İş parçacığında" not in caplog.text
