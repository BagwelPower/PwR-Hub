"""Arayüz duman testleri (ekransız çalışır)."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QLabel,
    QMessageBox,
    QPushButton,
)

from pwrhub import launcher  # noqa: E402
from pwrhub.db import Database  # noqa: E402
from pwrhub.models import SOURCE_STEAM, Game  # noqa: E402
from pwrhub.ui.game_grid import GAME_ROLE, fold  # noqa: E402
from pwrhub.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture
def window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("PWRHUB_DATA_DIR", str(tmp_path))
    monkeypatch.setattr("pwrhub.scanners.steam.find_steam_root", lambda: None)
    monkeypatch.setattr("pwrhub.scanners.epic.find_manifests_dir", lambda: None)
    # Tarama gerçek sistemi karıştırmasın; testte kütüphaneyi elle dolduruyoruz.
    monkeypatch.setattr(MainWindow, "start_scan", lambda self: None)
    monkeypatch.setattr(MainWindow, "start_monitor", lambda self: None)
    monkeypatch.setattr(MainWindow, "setup_tray", lambda self: None)
    # Testler internete çıkmasın.
    monkeypatch.setattr("pwrhub.updater.fetch_latest", lambda timeout=6.0: None)
    db_path = tmp_path / "ui.db"
    db = Database(db_path)
    db.sync_source(SOURCE_STEAM, [
        Game(source=SOURCE_STEAM, source_id=str(i), name=name, launch_uri=f"steam://rungameid/{i}")
        for i, name in enumerate(["Hades", "Celeste", "IŞIK Oyunu", "Portal 2", "Portal 10"])
    ])
    win = MainWindow(db, db_path)
    win.show()
    app.processEvents()
    yield win
    # Pencereyi Qt tarafında da hemen yok et; yoksa pencereler program
    # kapanışına kadar yaşar ve Qt kapanırken sorun çıkarabilir.
    win.close()
    win.deleteLater()
    app.processEvents()
    db.close()


def names(win):
    proxy = win._proxy
    return [proxy.index(r, 0).data(GAME_ROLE).name for r in range(proxy.rowCount())]


def test_fold_handles_turkish_letters():
    assert fold("IŞIK") == fold("ışık") == "işik"


def test_grid_lists_sorts_and_searches(window):
    assert names(window) == ["Celeste", "Hades", "IŞIK Oyunu", "Portal 2", "Portal 10"]

    window._sort.setCurrentIndex(window._sort.findData("name_desc"))
    assert names(window)[0] == "Portal 10"

    window._search.setText("ışık")
    assert names(window) == ["IŞIK Oyunu"]

    window._search.setText("böyle bir oyun yok")
    assert window._stack.currentIndex() == 1  # "eşleşen oyun yok" ekranı


def test_click_launches_once(window, monkeypatch):
    launched = []
    monkeypatch.setattr(launcher, "launch", lambda game: launched.append(game.name))
    game = window._proxy.index(0, 0).data(GAME_ROLE)
    window._grid.clicked.emit(window._proxy.index(0, 0))
    window._grid.clicked.emit(window._proxy.index(0, 0))  # ikinci tıklama yok sayılır
    assert launched == ["Celeste"]
    assert window._db.get_game(game.id).last_launched_at

    QApplication.processEvents()
    window._sort.setCurrentIndex(window._sort.findData("recent"))
    assert names(window)[0] == "Celeste"


def test_remove_and_restore_game(window, monkeypatch):
    from pwrhub.ui import main_window

    game = window._proxy.index(0, 0).data(GAME_ROLE)
    # Onay penceresinde "Vazgeç": hiçbir şey değişmez.
    monkeypatch.setattr(main_window.RemoveGameDialog, "exec", lambda self: 0)
    window._remove_game(game)
    assert "Celeste" in names(window)

    monkeypatch.setattr(main_window.RemoveGameDialog, "exec", lambda self: 1)
    window._remove_game(game)
    assert "Celeste" not in names(window)
    assert "kaldırıldı" in window._status.text()
    assert [g.name for g in window._db.list_removed_games()] == ["Celeste"]

    from pwrhub.ui.library_dialogs import RemovedGamesDialog
    dialog = RemovedGamesDialog(window._db)
    assert dialog._list.count() == 1
    dialog._restore()
    assert dialog.changed and dialog._list.isHidden()
    window._library_changed()
    assert "Celeste" in names(window)


def test_favorites_filter_and_rename(window, monkeypatch):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    window._set_favorite(hades, True)
    assert window._filter_buttons["favorites"].text() == "Favoriler  1"
    assert window._filter_buttons["epic"].isHidden()          # Epic oyunu yok
    window._set_filter("favorites")
    assert names(window) == ["Hades"]
    window._set_filter("all")
    assert len(names(window)) == 5

    window._set_filter("favorites")
    window._set_favorite(window._db.get_game(hades.id), False)
    assert names(window) == [] and window._stack.currentIndex() == 1
    window._set_filter("all")

    from pwrhub.ui.library_dialogs import GameOptionsDialog

    dialog = GameOptionsDialog(window._db.get_game(hades.id))
    dialog.name.setText("Yeraltı Macerası")
    dialog.save_to(window._db)
    window._library_changed()
    assert "Yeraltı Macerası" in names(window) and "Hades" not in names(window)
    dialog = GameOptionsDialog(window._db.get_game(hades.id))
    dialog.name.setText("")                                   # boş: bulunan ada döner
    dialog.save_to(window._db)
    window._library_changed()
    assert "Hades" in names(window)


# ---------------------------------------------------- 2. ve 3. aşama ekranları

from datetime import datetime, timedelta  # noqa: E402

from pwrhub.models import Sample  # noqa: E402
from pwrhub.ui.game_dialog import GameDialog  # noqa: E402


def add_session(db, game_id, minutes, with_samples=False):
    start = datetime.now().replace(microsecond=0) - timedelta(minutes=minutes + 5)
    session_id = db.start_session(game_id, start)
    db.touch_session(session_id, start + timedelta(minutes=minutes))
    if with_samples:
        for i in range(60):
            db.add_sample(session_id, Sample(start + timedelta(seconds=3 * i), cpu=40, mem=96, disk=5,
                                             game_mem=20, top_mem_name="chrome.exe", top_mem=50))
        db.set_session_score(session_id, 80)
    return session_id


def test_stats_page_shows_real_play_data(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    add_session(window._db, hades.id, 90)
    add_session(window._db, hades.id, 30)
    window._show_page(1)

    page = window._stats
    assert page._total._value.text() == "2 sa"
    assert page._count._value.text() == "2"
    assert sum(bar.seconds for bar in page._chart._bars) == 7200
    assert [row[1] for row in page._top._rows] == ["Hades"]
    assert not window._library_tools.isVisible()

    # Kütüphane kartı ve "En çok oynanan" sıralaması da güncellenir.
    window._show_page(0)
    window.reload_games()
    window._sort.setCurrentIndex(window._sort.findData("most_played"))
    assert names(window)[0] == "Hades"


def test_game_dialog_shows_report(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    plain = add_session(window._db, hades.id, 200)
    recorded = add_session(window._db, hades.id, 40, with_samples=True)

    dialog = GameDialog(window._db, window._db.get_game(hades.id), recorded)
    dialog.show()
    QApplication.processEvents()
    panel = dialog._report
    assert "80" in panel._score.text() and "Çok zorlandı" in panel._level.text()
    assert "Chrome (tarayıcı)" in panel._text.text()
    assert panel._cells[("mem", 2)].text() == "%96"
    assert panel._chart.isVisible() and len(panel._chart._times) == 60

    row = next(i for i, s in enumerate(dialog._sessions) if s.id == plain)
    dialog._list.setCurrentRow(row)
    assert "performans kaydı yok" in panel._text.text()
    assert not panel._chart.isVisible()
    dialog.close()


def test_session_events_update_library_and_open_report(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    window._on_session_started(hades.id)
    assert window._running == {hades.id}

    session_id = add_session(window._db, hades.id, 40, with_samples=True)
    window._on_session_ended(hades.id, session_id)
    assert window._running == set()
    assert len(window._dialogs) == 1                       # rapor kendiliğinden açıldı
    assert "40 dk" in window._status.text()
    window._dialogs[0].close()
    QApplication.processEvents()
    assert window._dialogs == []

    window._on_session_ended(hades.id, -1)                 # kaydedilmeyen kısa oturum
    assert window._dialogs == []


def test_optimize_page_lists_programs_and_saves_game_mode(window, monkeypatch):
    from pwrhub import boost, optimizer

    window._show_page(2)
    page = window._optimize
    QApplication.processEvents()
    page.refresh()                                   # gerçek sistemden canlı ölçüm
    assert page._cpu._value.text().startswith("%")
    assert not window._library_tools.isVisible()

    # Oyun Modu ayarları veritabanına yazılır; alt seçenekler ana anahtara bağlıdır.
    assert not page._enabled.isChecked() and not page._options[0].isEnabled()
    page._enabled.setChecked(True)
    assert window._db.get_flag(boost.KEY_ENABLED) and page._options[0].isEnabled()
    page._options[2].setChecked(False)
    assert window._db.get_flag(boost.KEY_POWER_PLAN, True) is False

    # "Kapat" yalnızca kullanıcı onaylarsa çalışır.
    closed = []
    monkeypatch.setattr(optimizer, "close_program", lambda program: closed.append(program.name) or (1, 0))
    program = optimizer.ProgramUsage("chrome.exe", "Chrome (tarayıcı)", pids=[1])
    monkeypatch.setattr("pwrhub.ui.optimize_page.QMessageBox.question",
                        lambda *a, **k: QMessageBox.StandardButton.No)
    page._close(program)
    assert closed == []
    monkeypatch.setattr("pwrhub.ui.optimize_page.QMessageBox.question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    page._close(program)
    assert closed == ["chrome.exe"]
    window._show_page(0)


def test_logo_assets_load(window):
    from pwrhub.ui.icon import ASSETS, app_icon, logo_pixmap

    assert not window.windowIcon().isNull()
    assert len(app_icon().availableSizes()) == 10
    assert logo_pixmap(64).width() == 64 and logo_pixmap(100).width() == 100
    ico = (ASSETS / "pwrhub.ico").read_bytes()
    assert ico[:4] == b"\x00\x00\x01\x00" and ico[4] == 9      # geçerli .ico, 9 boyut
    for name in ("logo.svg", "logo-mark.svg"):
        text = (ASSETS / name).read_text(encoding="utf-8")
        assert "linearGradient" in text and "<text" not in text   # yazı tipi gerektirmez


def test_cover_cache_is_bounded(window):
    from pwrhub.ui.covers import CoverCache

    cache = CoverCache()
    cache.MAX_ITEMS = 3
    games = [Game(source=SOURCE_STEAM, source_id=str(i), name=f"Oyun {i}") for i in range(5)]
    for game in games[:3]:
        cache.get(game)
    cache.get(games[0])                  # 0 yeniden kullanıldı: en eski artık 1
    cache.get(games[3])
    kept = {key[1] for key in cache._cache}
    assert kept == {"0", "2", "3"} and len(cache._cache) == 3


def test_settings_dialog_saves_preferences(window, tmp_path, monkeypatch):
    from pwrhub import updater
    from pwrhub.ui.settings_dialog import (
        KEY_CLOSE_TO_TRAY,
        KEY_SHOW_REPORT,
        SettingsDialog,
    )

    dialog = SettingsDialog(window._db)
    assert dialog.tray.isChecked() and dialog.report.isChecked() and dialog.updates.isChecked()
    dialog.tray.setChecked(False)
    dialog.report.setChecked(False)
    dialog.updates.setChecked(False)
    assert window._db.get_flag(KEY_CLOSE_TO_TRAY, True) is False
    assert window._db.get_flag(KEY_SHOW_REPORT, True) is False
    assert updater.enabled(window._db) is False
    assert "0 oturum" in dialog.usage.text()

    target = tmp_path / "disari.csv"
    monkeypatch.setattr("pwrhub.ui.settings_dialog.QFileDialog.getSaveFileName",
                        lambda *a, **k: (str(target), ""))
    monkeypatch.setattr("pwrhub.ui.settings_dialog.QMessageBox.information", lambda *a, **k: None)
    dialog._export()
    assert target.read_text(encoding="utf-8-sig").startswith("Oyun;Kaynak")


def test_report_popup_can_be_turned_off(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    window._db.set_flag("show_report", False)
    session_id = add_session(window._db, hades.id, 40, with_samples=True)
    window._on_session_ended(hades.id, session_id)
    assert window._dialogs == [] and "kaydedildi" in window._status.text()


def test_update_banner_flow(window, monkeypatch):
    from pwrhub import updater

    # Varsayılan açık: soru sorulmadan arka planda denetim başlar.
    started = []
    monkeypatch.setattr("pwrhub.ui.main_window.BackgroundJob.start", lambda self, *a: started.append(1))
    window.check_for_updates()
    assert started == [1] and not window._banner.isVisible()
    window._on_update_result("v99.0.0")
    assert window._banner.isVisible() and "v99.0.0" in window._banner.text.text()
    assert updater.is_due(window._db) is False                 # 6 saat içinde yeniden sorulmaz
    opened = []
    monkeypatch.setattr("pwrhub.ui.main_window.QDesktopServices.openUrl", lambda url: opened.append(url.toString()))
    window._banner.yes.click()
    assert opened == [updater.release_page("v99.0.0")] and not window._banner.isVisible()
    assert opened[0].endswith("/releases/tag/v99.0.0")

    # Uygulama açık kaldıkça saatte bir yeniden bakılır.
    assert window._update_timer.isActive() and window._update_timer.interval() == 3600 * 1000

    # Kullanıcı kapattıysa hiç denetlenmez.
    updater.set_enabled(window._db, False)
    window._db.set_setting(updater.KEY_LAST, "")
    window.check_for_updates()
    assert started == [1]



def test_game_dialog_overview_tab(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    add_session(window._db, hades.id, 90)
    add_session(window._db, hades.id, 40, with_samples=True)
    dialog = GameDialog(window._db, window._db.get_game(hades.id))
    assert dialog._tabs.currentIndex() == 0                     # oturum seçilmeden açılınca genel bakış
    assert len(dialog._days._bars) == 30 and sum(b.seconds for b in dialog._days._bars) == 130 * 60
    assert [score for _when, score in dialog._scores._points] == [80]
    assert dialog._tabs.tabText(1) == "Oturumlar (2)"
    dialog.close()


# ------------------------------------------------------- 1.0: başlatıcı özellikleri

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402


def test_game_options_dialog_saves(window, monkeypatch):
    from pwrhub.ui import main_window
    from pwrhub.ui.library_dialogs import GameOptionsDialog

    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    dialog = GameOptionsDialog(hades)
    assert not dialog.args.isEnabled()                 # Steam oyunu: Steam'den ayarlanır
    dialog.name.setText("Yeraltı")
    dialog.game_mode.setChecked(False)
    dialog.save_to(window._db)
    saved = window._db.get_game(hades.id)
    assert saved.name == "Yeraltı" and saved.use_game_mode is False

    manual = Game(id=99, source="manual", source_id="m", name="Elle", exe_path="C:\\o.exe",
                  original_name="Elle")
    dialog = GameOptionsDialog(manual)
    assert dialog.args.isEnabled() and dialog.admin.isEnabled()

    monkeypatch.setattr(main_window.GameOptionsDialog, "exec", lambda self: 1)
    monkeypatch.setattr(main_window.GameOptionsDialog, "save_to",
                        lambda self, db: db.rename_game(self.game.id, "Kısayolla"))
    window._grid.setCurrentIndex(window._proxy.index(0, 0))
    window._grid.setFocus()
    QTest.keyClick(window, Qt.Key.Key_F2)               # F2: seçili oyunun ayarları
    assert "Kısayolla" in names(window)


def test_delete_key_only_works_in_grid(window, monkeypatch):
    from pwrhub.ui import main_window

    opened = []
    monkeypatch.setattr(main_window.RemoveGameDialog, "exec", lambda self: opened.append(1) or 0)
    window._grid.setCurrentIndex(window._proxy.index(0, 0))
    window._search.setFocus()
    QTest.keyClick(window._search, Qt.Key.Key_Delete)   # arama kutusunda: oyun kaldırılmaz
    assert opened == []
    window._grid.setFocus()
    QTest.keyClick(window._grid, Qt.Key.Key_Delete)
    assert opened == [1]


def test_card_size_changes_and_is_remembered(window):
    from pwrhub.ui import style

    medium = window._delegate.sizeHint(None, window._proxy.index(0, 0))
    window._set_card_size("large")
    large = window._delegate.sizeHint(None, window._proxy.index(0, 0))
    assert large.width() > medium.width() and window._db.get_setting("card_size") == "large"
    window._step_card_size(-1)
    window._step_card_size(-1)
    window._step_card_size(-1)                          # en küçükte durur
    assert window._card_size == "small" and window._size_actions["small"].isChecked()
    assert window._delegate.scale == style.card_scale("small")


def test_tray_menu_lists_recent_games(window):
    from PySide6.QtWidgets import QMenu

    from pwrhub.ui.main_window import recent_games

    games = window._db.list_games()
    assert recent_games(games) == []
    for game in games[:3]:
        window._db.mark_launched(game.id)
        QTest.qWait(1100)  # zaman damgası saniye çözünürlüğünde
    recent = recent_games(window._db.list_games())
    assert [g.id for g in recent] == [g.id for g in reversed(games[:3])]

    menu = QMenu()
    window._fill_tray_menu(menu)
    texts = [a.text() for a in menu.actions() if a.text()]
    assert texts[0] == "Son oynananlar" and texts[1] == f"▶  {recent[0].name}"
    assert texts[-1] == "Çıkış"


def test_game_dialog_buttons(window, monkeypatch):
    launched = []
    monkeypatch.setattr(launcher, "launch", lambda game: launched.append(game.name))
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    window._open_game(hades)
    dialog = window._dialogs[-1]
    play = next(b for b in dialog.findChildren(QPushButton) if "Oyna" in b.text())
    play.click()
    assert launched == ["Hades"]
    dialog.close()


def test_page_shortcuts(window):
    QTest.keyClick(window, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)
    assert window._pages.currentIndex() == 1
    QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
    assert window._pages.currentIndex() == 0 and window._search.hasFocus()


# ------------------------------------------------------- 1.0: performans özellikleri

def test_break_reminder_in_main_window(window):
    from pwrhub import reminder

    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    start = datetime(2026, 11, 20, 20, 0)
    sid = window._db.start_session(hades.id, start)
    window._db.touch_session(sid, start + timedelta(minutes=1))
    window._running.add(hades.id)

    window.check_breaks(start + timedelta(minutes=70))             # kapalı: bildirim yok
    assert "Mola" not in window._status.text()
    window._db.set_setting(reminder.KEY, "60")
    window.check_breaks(start + timedelta(minutes=70))
    assert "Mola zamanı" in window._status.text() and window._breaks[hades.id] == 60
    assert "1 saat 10 dakika süredir" in window._status.text()   # gerçek süre yazılır
    window._status.setText("")
    window.check_breaks(start + timedelta(minutes=80))             # aynı saat için ikinci kez yok
    assert window._status.text() == ""
    window._on_session_ended(hades.id, -1)                        # oyun çöktü...
    window._running.add(hades.id)                                 # ...hemen yeniden açıldı (oturum sürer)
    window._status.setText("")
    window.check_breaks(start + timedelta(minutes=75))
    assert window._status.text() == ""                            # aynı hatırlatma tekrar gelmez


def test_report_copy_and_history_line(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    for score in (10, 12, 8):
        sid = add_session(window._db, hades.id, 60)                    # raporlanan oturumdan önce
        window._db.set_session_score(sid, score)
    later = add_session(window._db, hades.id, 20)                      # sonra: karşılaştırmaya girmez
    window._db.set_session_score(later, 95)
    recorded = add_session(window._db, hades.id, 40, with_samples=True)   # not 80
    dialog = GameDialog(window._db, window._db.get_game(hades.id), recorded)
    panel = dialog._report
    assert "belirgin şekilde daha zorlu" in panel._text.text() and "ortalamandan (10)" in panel._text.text()
    panel._copy.click()
    copied = QApplication.clipboard().text()
    assert copied.startswith("PwR Hub performans raporu: Hades") and "daha zorlu" in copied
    assert panel._copy.text() == "Kopyalandı"
    dialog.close()


def test_optimize_page_shows_system_info(window, monkeypatch):
    from pwrhub import sysinfo

    fake = sysinfo.SystemInfo(cpu="Deneme İşlemci", cores=6, threads=12, memory=16 * 1024 ** 3,
                              gpus=[sysinfo.Gpu("Deneme Ekran Kartı", 8 * 1024 ** 3)], os="Windows 11 Pro 23H2",
                              disks=[sysinfo.Disk("C:\\", 500 * 1024 ** 3, 8 * 1024 ** 3)])
    monkeypatch.setattr(sysinfo, "collect", lambda: fake)
    window._show_page(2)
    page = window._optimize
    page.wait_for_info()
    QApplication.processEvents()                                   # sonuç sinyali arayüze ulaşsın
    text = page._info.text()
    assert "Deneme İşlemci · 6 çekirdek / 12 iş parçacığı" in text and "16 GB" in text
    assert "Deneme Ekran Kartı (8.0 GB)" in text and "Windows 11 Pro 23H2" in text
    assert page._disk_warning.isVisible() and "C:\\ diskinde yer azaldı" in page._disk_warning.text()
    window._show_page(0)


def test_tray_menu_escapes_ampersand(window):
    from PySide6.QtWidgets import QMenu

    game = window._db.list_games()[0]
    window._db.rename_game(game.id, "Command & Conquer")
    window._db.mark_launched(game.id)
    menu = QMenu()
    window._fill_tray_menu(menu)
    assert "▶  Command && Conquer" in [a.text() for a in menu.actions()]


def test_copy_timer_is_safe_after_dialog_closes(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    recorded = add_session(window._db, hades.id, 40, with_samples=True)
    window._open_game(window._db.get_game(hades.id), recorded)
    dialog = window._dialogs[-1]
    dialog._report._copy.click()
    dialog.close()                                   # 2 sn dolmadan kapatıldı
    QApplication.processEvents()
    QTest.qWait(2300)                                # zamanlayıcı silinmiş düğmeye dokunmamalı


def test_background_job_reports_errors_and_results():
    from pwrhub.ui.background import BackgroundJob

    results = []
    ok = BackgroundJob(lambda: 42, "deneme")
    ok.done.connect(results.append)
    bad = BackgroundJob(lambda: 1 / 0, "hatali")
    bad.done.connect(results.append)
    ok.start()
    bad.start()
    assert ok.wait(2000) and bad.wait(2000)
    QApplication.processEvents()
    assert sorted(results, key=str) == [42, None]   # hata olsa da "bitti" bildirilir


def test_report_explains_cleaned_measurements(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    sid = add_session(window._db, hades.id, 30)
    window._db.set_session_score(sid, 57)                         # ölçümleri temizlenmiş oturum
    dialog = GameDialog(window._db, window._db.get_game(hades.id), sid)
    assert "zorlanma notu 57 (Zorlandı)" in dialog._report._text.text()
    assert not dialog._report._copy.isEnabled()
    dialog.close()


def test_cancelled_launch_is_not_counted(window, monkeypatch):
    def cancelled(game):
        raise launcher.LaunchCancelled()

    monkeypatch.setattr(launcher, "launch", cancelled)
    game = window._proxy.index(0, 0).data(GAME_ROLE)
    window._grid.clicked.emit(window._proxy.index(0, 0))
    assert not window._db.get_game(game.id).last_launched_at and "başlatılıyor" not in window._status.text()


def test_hardware_names_are_escaped(window, monkeypatch):
    from pwrhub import sysinfo

    page = window._optimize
    page._show_sysinfo(sysinfo.SystemInfo(cpu="X", gpus=[sysinfo.Gpu("AMD Radeon R7 & R5 <Series>")]))
    assert "AMD Radeon R7 &amp; R5 &lt;Series&gt;" in page._info.text()


def test_break_marks_pruned_only_for_finished_sessions(window):
    from pwrhub import reminder

    window._db.set_setting(reminder.KEY, "60")
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    start = datetime(2026, 11, 20, 20, 0)
    sid = window._db.start_session(hades.id, start)
    window._db.touch_session(sid, start + timedelta(minutes=1))
    window._running.add(hades.id)
    window.check_breaks(start + timedelta(minutes=61))
    window._breaks.update({1000 + i: 60 for i in range(60)})     # eski, bitmiş oturumlar
    window._status.setText("")
    window.check_breaks(start + timedelta(minutes=70))
    assert window._breaks == {sid: 60} and window._status.text() == ""   # devam eden korunur, tekrar yok


def test_renaming_updates_open_game_page(window, monkeypatch):
    from pwrhub.ui import main_window

    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    window._open_game(hades)
    dialog = window._dialogs[-1]
    monkeypatch.setattr(main_window.GameOptionsDialog, "exec", lambda self: 1)
    monkeypatch.setattr(main_window.GameOptionsDialog, "save_to",
                        lambda self, db: db.rename_game(self.game.id, "Hades I"))
    window._open_options(hades)
    assert dialog._title.text() == "Hades I" and dialog.windowTitle() == "Hades I"
    dialog.close()


def test_options_dialog_explains_unused_manual_settings(window):
    from pwrhub.ui.library_dialogs import GameOptionsDialog

    game = Game(id=5, source="steam", source_id="5", name="Oyun", original_name="Oyun",
                launch_uri="steam://rungameid/5", custom_args="-windowed", run_as_admin=True)
    dialog = GameOptionsDialog(game)
    texts = " ".join(label.text() for label in dialog.findChildren(QLabel))
    assert "artık kullanılmıyor" in texts and '"-windowed"' in texts and "yönetici" in texts


def test_report_shows_fps_chart_when_measured(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    start = datetime.now().replace(microsecond=0) - timedelta(minutes=30)
    session_id = window._db.start_session(hades.id, start)
    window._db.touch_session(session_id, start + timedelta(minutes=20))
    for i in range(40):
        window._db.add_sample(session_id, Sample(start + timedelta(seconds=3 * i), cpu=30, mem=40, disk=5,
                                                 fps=144 if i != 20 else 90, fps_low=120 if i != 20 else 30,
                                                 frame_spikes=3 if i == 20 else 0))
    dialog = GameDialog(window._db, window._db.get_game(hades.id), session_id)
    dialog.show()
    QApplication.processEvents()
    panel = dialog._report
    assert panel._fps_chart.isVisible() and len(panel._fps_chart._times) == 40
    assert panel._fps_chart._max == 150 and panel._fps_chart._label(144) == "144"
    assert "FPS" in panel._text.text() and "3 kez" in panel._text.text()
    dialog.close()


def test_settings_dialog_fps_section(window, monkeypatch):
    from pwrhub import fps
    from pwrhub.ui.settings_dialog import SettingsDialog

    monkeypatch.setattr(fps, "bundled_exe", lambda: "PresentMon.exe")
    monkeypatch.setattr(fps, "has_permission", lambda: False)
    dialog = SettingsDialog(window._db)
    assert dialog.fps.isChecked() and not dialog.fps_permission.isHidden()
    asked = []
    monkeypatch.setattr(fps, "request_permission", lambda: asked.append(1))
    monkeypatch.setattr("pwrhub.ui.settings_dialog.QMessageBox.information", lambda *a, **k: None)
    dialog._grant_fps_permission()
    assert asked == [1]
    dialog.fps.setChecked(False)
    assert window._db.get_flag(fps.KEY_ENABLED, True) is False

    monkeypatch.setattr(fps, "has_permission", lambda: True)
    dialog._refresh_fps()
    assert dialog.fps_permission.isHidden() and "Hazır" in dialog.fps_status.text()


def test_square_store_logo_is_drawn_as_icon(window, tmp_path, monkeypatch):
    from PySide6.QtGui import QColor, QPixmap

    from pwrhub.ui.covers import CoverCache

    logo = QPixmap(150, 150)
    logo.fill(QColor("#00ff00"))
    path = tmp_path / "Logo.png"
    logo.save(str(path))
    drawn = []
    original = CoverCache._draw_placeholder
    monkeypatch.setattr(CoverCache, "_draw_placeholder",
                        lambda self, painter, game, w, h, dpr, logo=None: (drawn.append(logo is not None),
                                                                           original(self, painter, game, w, h,
                                                                                    dpr, logo)))
    game = Game(source="xbox", source_id="x", name="Sky Racer", cover_path=str(path))
    pixmap = CoverCache().get(game)
    assert not pixmap.isNull() and drawn == [True]     # kırpılmadı, simge olarak çizildi


def test_one_click_update_flow(window, monkeypatch):
    from pwrhub import selfupdate

    release = selfupdate.Release("v99.0.0", installer=selfupdate.Asset(
        "PwRHub-Kurulum-99.0.0.exe", selfupdate.DOWNLOAD_PREFIX + "v99.0.0/PwRHub-Kurulum-99.0.0.exe", 3))
    monkeypatch.setattr(selfupdate, "install_kind", lambda: selfupdate.INSTALLED)
    window._on_update_result(release)
    assert window._banner.yes.text() == "Güncelle" and "Neler yeni" in window._banner.text.text()

    applied, quits = [], []
    monkeypatch.setattr(selfupdate, "download", lambda asset, folder, report, cancelled: (report(50), "kurulum.exe")[1])
    monkeypatch.setattr(selfupdate, "apply", lambda path, kind: applied.append((path, kind)))
    monkeypatch.setattr(window, "quit", lambda: quits.append(1))
    window._banner.yes.click()
    for _ in range(50):
        QApplication.processEvents()
        if window._download is None:
            break
        import time
        time.sleep(0.02)
    assert applied == [("kurulum.exe", selfupdate.INSTALLED)]
    assert "yeniden açılacak" in window._banner.text.text()

    # İndirme hatası: kullanıcıya söylenir ve indirme sayfası önerilir.
    window._on_downloaded(release, selfupdate.INSTALLED, selfupdate.UpdateError("Güncelleme indirilemedi: ağ yok"))
    assert "ağ yok" in window._banner.text.text() and window._banner.yes.text() == "İndirme sayfasını aç"

    # Kaynak koddan çalışırken (exe değil) yalnızca sayfa açılır.
    monkeypatch.setattr(selfupdate, "install_kind", lambda: "")
    window._on_update_result(release)
    assert window._banner.yes.text() == "İndirme sayfasını aç"


def test_live_alert_is_shown(window):
    shown = []

    class Tray:
        def showMessage(self, *args):
            shown.append(args)

    window._tray = Tray()
    window._on_alert("Ekran kartı çok ısındı: 93°C", "Oyunda FPS sınırı koy.")
    window._tray = None
    assert shown and shown[0][0] == "Ekran kartı çok ısındı: 93°C"
    assert "93°C" in window._status.text()


def test_store_playtime_in_game_dialog(window):
    hades = next(g for g in window._db.list_games() if g.name == "Hades")
    window._db.conn.execute("UPDATE games SET platform_seconds = 72000 WHERE id = ?", (hades.id,))
    dialog = GameDialog(window._db, window._db.get_game(hades.id))
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert "20 sa" in texts and any("Steam kaydı" in t for t in texts)
    dialog.close()
