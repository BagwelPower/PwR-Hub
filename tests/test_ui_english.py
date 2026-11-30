"""İngilizce arayüz: bütün ekranlar açıldığında Türkçe metin kalmamalı."""

import re
from datetime import datetime, timedelta

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QTabWidget,
    QWidget,
)

from pwrhub import i18n  # noqa: E402
from pwrhub.db import Database  # noqa: E402
from pwrhub.locale.en import CATALOG  # noqa: E402
from pwrhub.models import SOURCE_STEAM, Game, Sample  # noqa: E402
from pwrhub.ui.main_window import MainWindow  # noqa: E402

GAMES = ["Hades", "Celeste"]
TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
# Türkçede sık geçen, İngilizcede olmayan sözcükler
TURKISH_WORDS = re.compile(r"\b(ve|için|bir|oyun|oyunlar|oturum|kaydı|yok|bu|ile|olarak|kaydet|kapat|"
                           r"ekle|yenile|ayarlar|genel|veriler|hakkında|tümü|süre|bellek|işlemci)\b",
                           re.IGNORECASE)


def _texts(widget: QWidget) -> list[str]:
    found = [widget.windowTitle(), widget.toolTip()]
    for child in [widget] + widget.findChildren(QWidget):
        found.append(child.toolTip())
        if isinstance(child, QLabel):
            found.append(child.text())
        elif isinstance(child, QAbstractButton):
            found.append(child.text())
        elif isinstance(child, QLineEdit):
            found.append(child.placeholderText())
        elif isinstance(child, QComboBox):
            found += [child.itemText(i) for i in range(child.count())]
        elif isinstance(child, QTabWidget):
            found += [child.tabText(i) for i in range(child.count())]
        elif isinstance(child, QListWidget):
            found += [child.item(i).text() for i in range(child.count())]
        elif isinstance(child, QMenu):
            found += [a.text() for a in child.actions()]
        for action in child.actions():
            found.append(action.text())
            if action.menu():
                found += [a.text() for a in action.menu().actions()]
    return found


def _vocabulary() -> set[str]:
    """Çeviri sözlüğünün Türkçe tarafında geçip İngilizce tarafında hiç geçmeyen sözcükler."""
    def words(text):
        return {w.lower() for w in re.findall(r"[A-Za-zçğıöşüÇĞİÖŞÜ]{3,}", re.sub(r"<[^>]+>|\{[^}]*\}", " ", text))}
    turkish = set().union(*(words(k) for k in CATALOG))
    english = set().union(*(words(v) for v in CATALOG.values()))
    return turkish - english


VOCABULARY = _vocabulary()


def _turkish_left(widget: QWidget) -> list[str]:
    bad = []
    for text in _texts(widget):
        plain = re.sub(r"<[^>]+>", " ", text or "")
        for name in GAMES + [name for _code, name in i18n.LANGUAGES]:
            plain = plain.replace(name, "")
        tokens = {w.lower() for w in re.findall(r"[A-Za-zçğıöşüÇĞİÖŞÜ]{3,}", plain)}
        if TURKISH.search(plain) or TURKISH_WORDS.search(plain) or tokens & VOCABULARY:
            bad.append(plain.strip())
    return sorted(set(bad))


@pytest.fixture
def english_window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    i18n.set_language("en")
    monkeypatch.setenv("PWRHUB_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(MainWindow, "start_scan", lambda self: None)
    monkeypatch.setattr(MainWindow, "start_monitor", lambda self: None)
    monkeypatch.setattr(MainWindow, "setup_tray", lambda self: None)
    monkeypatch.setattr("pwrhub.updater.fetch_latest", lambda timeout=6.0: None)
    db = Database(tmp_path / "en.db")
    db.sync_source(SOURCE_STEAM, [Game(source=SOURCE_STEAM, source_id=str(i), name=name,
                                       launch_uri=f"steam://rungameid/{i}") for i, name in enumerate(GAMES)])
    hades = db.list_games()[0]
    start = datetime.now().replace(microsecond=0) - timedelta(hours=2)
    session = db.start_session(hades.id, start)
    db.touch_session(session, start + timedelta(minutes=40))
    for i in range(50):
        db.add_sample(session, Sample(start + timedelta(seconds=3 * i), cpu=50, mem=96, disk=5, game_mem=20,
                                      top_mem_name="chrome.exe", top_mem=50, gpu=None,
                                      fps=120, fps_low=90 if i != 10 else 20, frame_spikes=1 if i == 10 else 0))
    db.set_session_score(session, 80)
    win = MainWindow(db, tmp_path / "en.db")
    win.show()
    app.processEvents()
    try:
        yield win, db, hades, session
    finally:
        i18n.set_language("tr")
        win.close()
        win.deleteLater()
        app.processEvents()
        db.close()


def test_main_window_pages_are_english(english_window):
    win, db, _hades, _session = english_window
    win.reload_games()
    for page in range(3):
        win._show_page(page)
        QApplication.processEvents()
        assert _turkish_left(win) == [], page


def test_dialogs_are_english(english_window, monkeypatch):
    from pwrhub import fps
    from pwrhub.ui.game_dialog import GameDialog
    from pwrhub.ui.library_dialogs import (
        GameOptionsDialog,
        ManualPathsDialog,
        RemovedGamesDialog,
        RemoveGameDialog,
    )
    from pwrhub.ui.settings_dialog import SettingsDialog

    win, db, hades, session = english_window
    monkeypatch.setattr(fps, "bundled_exe", lambda: "PresentMon.exe")
    monkeypatch.setattr(fps, "has_permission", lambda: False)
    game = db.get_game(hades.id)
    dialogs = [SettingsDialog(db), GameDialog(db, game, session), GameDialog(db, game),
               GameOptionsDialog(game), RemoveGameDialog(game), RemovedGamesDialog(db), ManualPathsDialog(db)]
    for dialog in dialogs:
        dialog.show()
        QApplication.processEvents()
        assert _turkish_left(dialog) == [], type(dialog).__name__
        dialog.close()


def test_report_text_is_english(english_window):
    from pwrhub import report

    _win, db, _hades, session = english_window
    result = report.analyze(db.list_samples(session), "Hades", memory_gb=8)
    text = report.as_text(result, "Hades", datetime(2026, 11, 30, 21, 0), "40 min")
    assert "Heavily strained" in text and "The game ran at 120 FPS" in text
    assert "Chrome (browser)" in text and "16 GB is recommended" in text
    assert not TURKISH.search(text.replace("Hades", "")), text
