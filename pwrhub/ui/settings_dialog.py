"""Ayarlar penceresi: genel tercihler, kütüphane, veriler ve hakkında."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pwrhub import __version__, autostart, config, fps, reminder, updater
from pwrhub.db import Database
from pwrhub.export import write_sessions_csv
from pwrhub.ui.library_dialogs import ManualPathsDialog, RemovedGamesDialog
from pwrhub.ui.widgets import Card

# Ayar anahtarları (diğer modüllerle ortak)
KEY_CLOSE_TO_TRAY = "close_to_tray"
KEY_SHOW_REPORT = "show_report"

CLEANUP_OPTIONS = [(30, "30 günden eski"), (90, "90 günden eski"), (180, "6 aydan eski"), (365, "1 yıldan eski")]
_MB = 1024 * 1024


def format_size(count: int) -> str:
    """Bayt sayısını okunur yazar: 845 KB, 12.4 MB."""
    if count < _MB:
        return f"{max(count // 1024, 1)} KB"
    return f"{count / _MB:.1f} MB"


def _note(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setWordWrap(True)
    return label


class SettingsDialog(QDialog):
    libraryChanged = Signal()   # kaldırılan oyun geri getirildi ya da klasör listesi değişti

    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self._db = db
        self.setWindowTitle("Ayarlar")
        self.resize(640, 780)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 16)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 18, 20, 8)
        layout.setSpacing(14)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        # ---------------------------------------------------------------- genel
        general = Card("Genel")
        self.autostart = QCheckBox("Windows açılınca PwR Hub'ı başlat")
        self.autostart.setChecked(autostart.is_enabled())
        self.autostart.setEnabled(autostart.SUPPORTED)
        self.autostart.toggled.connect(self._set_autostart)
        general.body.addWidget(self.autostart)

        self.tray = self._flag(general, KEY_CLOSE_TO_TRAY, True,
                               "Pencere kapatılınca arka planda çalışmaya devam et")
        general.body.addWidget(_note("Kapalıysa pencereyi kapatınca PwR Hub tamamen kapanır "
                                     "ve oyun oturumları kaydedilmez."))
        self.report = self._flag(general, KEY_SHOW_REPORT, True,
                                 "Oyun bitince performans raporunu göster")

        self.updates = QCheckBox("Yeni sürüm çıkınca haber ver")
        self.updates.setChecked(updater.consent(db) == "1")
        self.updates.toggled.connect(lambda on: db.set_setting(updater.KEY_ENABLED, "1" if on else "0"))
        general.body.addWidget(self.updates)
        general.body.addWidget(_note("Açıksa günde en fazla bir kez GitHub'a yalnızca \"en son "
                                     "sürüm hangisi\" diye sorulur; hiçbir kişisel veri gönderilmez."))

        row = QHBoxLayout()
        row.addWidget(QLabel("Mola hatırlatıcısı"))
        self.breaks = QComboBox()
        for minutes, label in reminder.OPTIONS:
            self.breaks.addItem(label, minutes)
        self.breaks.setCurrentIndex(max(self.breaks.findData(reminder.interval(db)), 0))
        self.breaks.currentIndexChanged.connect(
            lambda _i: db.set_setting(reminder.KEY, str(self.breaks.currentData())))
        row.addWidget(self.breaks)
        row.addStretch(1)
        general.body.addLayout(row)
        general.body.addWidget(_note("Uzun oturumlarda seçtiğin aralıkla bildirim gösterir."))
        layout.addWidget(general)

        # ---------------------------------------------------------------- FPS
        frames = Card("FPS ölçümü")
        self.fps = self._flag(frames, fps.KEY_ENABLED, True,
                              "Oyun açıkken FPS ve kare sürelerini ölç")
        frames.body.addWidget(_note(
            "Ölçüm Intel'in açık kaynaklı PresentMon aracıyla, Windows'un kendi kayıtlarından "
            "yapılır; oyuna hiçbir şey eklenmez ve hile korumalarıyla sorun çıkarmaz."))
        self.fps_status = _note("")
        frames.body.addWidget(self.fps_status)
        self.fps_permission = QPushButton("İzin ver…")
        self.fps_permission.clicked.connect(self._grant_fps_permission)
        row = QHBoxLayout()
        row.addWidget(self.fps_permission)
        row.addStretch(1)
        frames.body.addLayout(row)
        layout.addWidget(frames)
        self._refresh_fps()

        # ------------------------------------------------------------- kütüphane
        library = Card("Kütüphane")
        row = QHBoxLayout()
        removed = QPushButton("Kaldırılan oyunlar…")
        removed.clicked.connect(self._open_removed)
        folders = QPushButton("Eklenen klasörler…")
        folders.clicked.connect(self._open_folders)
        row.addWidget(removed)
        row.addWidget(folders)
        row.addStretch(1)
        library.body.addLayout(row)
        layout.addWidget(library)

        # ---------------------------------------------------------------- veriler
        data = Card("Veriler")
        self.usage = _note("")
        data.body.addWidget(self.usage)
        export = QPushButton("Oynama geçmişini dışa aktar (CSV)…")
        export.clicked.connect(self._export)
        open_dir = QPushButton("Veri klasörünü aç")
        open_dir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(config.data_dir()))))
        row = QHBoxLayout()
        row.addWidget(export)
        row.addWidget(open_dir)
        row.addStretch(1)
        data.body.addLayout(row)

        data.body.addWidget(_note("Eski oturumların ayrıntılı performans ölçümlerini silerek yer "
                                  "açabilirsin. Oynama süreleri ve zorlanma notları korunur; "
                                  "yalnızca o oturumların grafikleri gider."))
        row = QHBoxLayout()
        self.cleanup_age = QComboBox()
        for days, label in CLEANUP_OPTIONS:
            self.cleanup_age.addItem(label, days)
        self.cleanup_age.setCurrentIndex(1)
        cleanup = QPushButton("Ölçümleri temizle")
        cleanup.clicked.connect(self._cleanup)
        row.addWidget(self.cleanup_age)
        row.addWidget(cleanup)
        row.addStretch(1)
        data.body.addLayout(row)
        layout.addWidget(data)

        # ---------------------------------------------------------------- hakkında
        about = Card("Hakkında")
        about.body.addWidget(QLabel(f"PwR Hub {__version__}  ·  MIT lisansı  ·  açık kaynak"))
        page = QPushButton("GitHub sayfasını aç")
        page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(updater.RELEASES_PAGE.rsplit("/releases", 1)[0])))
        row = QHBoxLayout()
        row.addWidget(page)
        row.addStretch(1)
        about.body.addLayout(row)
        layout.addWidget(about)
        layout.addStretch(1)

        close = QPushButton("Kapat")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(20, 0, 20, 0)
        bottom.addStretch(1)
        bottom.addWidget(close)
        outer.addLayout(bottom)
        self._refresh_usage()

    # ------------------------------------------------------------------ yardımcılar

    def _flag(self, card: Card, key: str, default: bool, text: str) -> QCheckBox:
        box = QCheckBox(text)
        box.setChecked(self._db.get_flag(key, default))
        box.toggled.connect(lambda on: self._db.set_flag(key, on))
        card.body.addWidget(box)
        return box

    def _refresh_usage(self) -> None:
        sessions = len(self._db.list_sessions())
        self.usage.setText(f"Kayıtlı {sessions} oturum  ·  veritabanı {format_size(self._db.size_bytes())}")

    def _refresh_fps(self) -> None:
        if fps.bundled_exe() is None:
            text, need = "Bu sürümde FPS ölçüm aracı bulunmuyor.", False
        elif fps.has_permission():
            text, need = "Hazır: oyun açıldığında FPS kendiliğinden ölçülür.", False
        else:
            text = ("Windows, kare bilgilerini yalnızca izin verilen hesaplara gösterir. "
                    "\"İzin ver\" ile hesabını bir kez \"Performans Günlüğü Kullanıcıları\" "
                    "grubuna ekleyebilirsin (yönetici onayı istenir). Değişiklik, Windows "
                    "oturumunu kapatıp açınca geçerli olur.")
            need = True
        self.fps_status.setText(text)
        self.fps_permission.setVisible(need)

    def _grant_fps_permission(self) -> None:
        try:
            fps.request_permission()
        except fps.PermissionCancelled:
            return
        except OSError as exc:
            QMessageBox.warning(self, "İzin verilemedi", f"Hesap gruba eklenemedi:\n{exc}")
            return
        QMessageBox.information(
            self, "Neredeyse hazır",
            "Onay verdiysen hesabın gruba eklendi. FPS ölçümünün başlaması için Windows "
            "oturumunu kapatıp yeniden aç (ya da bilgisayarı yeniden başlat).")

    def _set_autostart(self, enabled: bool) -> None:
        if not autostart.set_enabled(enabled):
            QMessageBox.warning(self, "Ayar değiştirilemedi", "Windows başlangıç ayarı kaydedilemedi.")

    def _open_removed(self) -> None:
        dialog = RemovedGamesDialog(self._db, self)
        dialog.exec()
        if dialog.changed:
            self.libraryChanged.emit()

    def _open_folders(self) -> None:
        dialog = ManualPathsDialog(self._db, self)
        dialog.exec()
        if dialog.changed:
            self.libraryChanged.emit()

    def _export(self) -> None:
        default = str(config.data_dir().parent / f"PwRHub-oynama-gecmisi-{datetime.now():%Y-%m-%d}.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Oynama geçmişini kaydet", default, "CSV dosyası (*.csv)")
        if not path:
            return
        try:
            count = write_sessions_csv(self._db, path)
        except OSError as exc:
            QMessageBox.warning(self, "Dışa aktarılamadı", str(exc))
            return
        QMessageBox.information(self, "Dışa aktarıldı", f"{count} oturum kaydedildi:\n{path}")

    def _cleanup(self) -> None:
        days = self.cleanup_age.currentData()
        cutoff = datetime.now() - timedelta(days=days)
        sessions, samples = self._db.count_samples_before(cutoff)
        if samples == 0:
            QMessageBox.information(self, "Temizlenecek kayıt yok",
                                    f"{self.cleanup_age.currentText()} performans ölçümü bulunmuyor.")
            return
        answer = QMessageBox.question(
            self, "Ölçümler silinsin mi?",
            f"{sessions} oturumun ayrıntılı performans ölçümleri silinecek. Oynama süreleri ve "
            "zorlanma notları korunur. Bu işlem geri alınamaz.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        before = self._db.size_bytes()
        self._db.delete_samples_before(cutoff)
        freed = max(before - self._db.size_bytes(), 0)
        self._refresh_usage()
        QMessageBox.information(self, "Temizlendi", f"{format_size(freed)} yer açıldı.")
