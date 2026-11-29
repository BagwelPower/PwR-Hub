"""Kütüphane yönetim pencereleri: oyun kaldırma, kaldırılanları geri getirme,
elle eklenen klasörler."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from pwrhub import stats
from pwrhub.db import Database
from pwrhub.models import Game


def _buttons(*widgets) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch(1)
    for widget in widgets:
        row.addWidget(widget)
    return row


class RemoveGameDialog(QDialog):
    """Bir oyunu kütüphaneden kaldırmadan önce onay ister."""

    def __init__(self, game: Game, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Kütüphaneden kaldır")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel(f"{game.name} kütüphaneden kaldırılsın mı?")
        title.setObjectName("cardTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        info = QLabel(
            "Oyun bilgisayarından silinmez; yalnızca PwR Hub kütüphanesinden çıkar ve "
            "artık izlenmez. İstediğin zaman Ayarlar → Kaldırılan oyunlar bölümünden "
            "geri getirebilirsin."
        )
        info.setObjectName("muted")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.delete_history = QCheckBox("Oynama geçmişini ve performans kayıtlarını da sil")
        if game.session_count:
            played = stats.format_duration(game.total_seconds)
            self.delete_history.setToolTip(
                f"{game.session_count} oturum, toplam {played}. Bu işlem geri alınamaz.")
        else:
            self.delete_history.setEnabled(False)   # silinecek geçmiş yok
        layout.addWidget(self.delete_history)

        cancel = QPushButton("Vazgeç")
        cancel.clicked.connect(self.reject)
        confirm = QPushButton("Kaldır")
        confirm.setObjectName("primary")
        confirm.clicked.connect(self.accept)
        layout.addLayout(_buttons(cancel, confirm))


class RemovedGamesDialog(QDialog):
    """Kaldırılan oyunları listeler; seçileni kütüphaneye geri getirir."""

    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self._db = db
        self.changed = False
        self.setWindowTitle("Kaldırılan oyunlar")
        self.resize(540, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)

        info = QLabel("Geri getirdiğin oyun kütüphanede yeniden görünür ve yeniden izlenir.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        layout.addWidget(info)

        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(lambda _item: self._restore())
        layout.addWidget(self._list, 1)
        self._empty = QLabel("Kaldırılmış oyun yok.")
        self._empty.setObjectName("muted")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._empty)

        self._restore_btn = QPushButton("Geri getir")
        self._restore_btn.clicked.connect(self._restore)
        close = QPushButton("Kapat")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        layout.addLayout(_buttons(self._restore_btn, close))
        self._reload()

    def _reload(self) -> None:
        self._list.clear()
        for game in self._db.list_removed_games():
            text = f"{game.name}  ·  {game.source_label}"
            if not game.installed:
                text += "  ·  bilgisayarda bulunamadı"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, game.id)
            self._list.addItem(item)
        has_items = self._list.count() > 0
        self._list.setVisible(has_items)
        self._empty.setVisible(not has_items)
        self._restore_btn.setEnabled(has_items)
        if has_items:
            self._list.setCurrentRow(0)

    def _restore(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        self._db.set_removed(item.data(Qt.ItemDataRole.UserRole), False)
        self.changed = True
        self._reload()


class ManualPathsDialog(QDialog):
    """Kullanıcının eklediği klasör ve .exe'leri listeler, kaldırmasına izin verir."""

    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self._db = db
        self.changed = False
        self.setWindowTitle("Eklenen klasörler ve oyunlar")
        self.resize(560, 360)

        layout = QVBoxLayout(self)
        info = QLabel("Buradan kaldırdığın yollardaki oyunlar kütüphaneden çıkar. Dosyaların silinmez.")
        info.setObjectName("muted")
        info.setWordWrap(True)
        layout.addWidget(info)

        self._list = QListWidget()
        layout.addWidget(self._list, 1)

        remove = QPushButton("Seçileni kaldır")
        remove.clicked.connect(self._remove_selected)
        close = QPushButton("Kapat")
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(remove)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        self._reload()

    def _reload(self) -> None:
        self._list.clear()
        for path, _kind in self._db.list_manual_paths():
            self._list.addItem(path)

    def _remove_selected(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        self._db.remove_manual_path(item.text())
        self.changed = True
        self._reload()
