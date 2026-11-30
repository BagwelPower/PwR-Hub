"""Kütüphane yönetim pencereleri: oyun kaldırma, kaldırılanları geri getirme,
elle eklenen klasörler."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from pwrhub import stats
from pwrhub.db import Database
from pwrhub.i18n import tr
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
        self.setWindowTitle(tr("Kütüphaneden kaldır"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        title = QLabel(tr('{name} kütüphaneden kaldırılsın mı?').format(name=game.name))
        title.setObjectName("cardTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        info = QLabel(
            tr("Oyun bilgisayarından silinmez; yalnızca PwR Hub kütüphanesinden çıkar ve "
            "artık izlenmez. İstediğin zaman Ayarlar → Kaldırılan oyunlar bölümünden "
            "geri getirebilirsin.")
        )
        info.setObjectName("muted")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.delete_history = QCheckBox(tr("Oynama geçmişini ve performans kayıtlarını da sil"))
        if game.session_count:
            played = stats.format_duration(game.tracked_seconds)
            self.delete_history.setToolTip(
                tr('{session_count} oturum, toplam {played}. Bu işlem geri alınamaz.').format(
                        session_count=game.session_count, played=played))
        else:
            self.delete_history.setEnabled(False)   # silinecek geçmiş yok
        layout.addWidget(self.delete_history)

        cancel = QPushButton(tr("Vazgeç"))
        cancel.clicked.connect(self.reject)
        confirm = QPushButton(tr("Kaldır"))
        confirm.setObjectName("primary")
        confirm.clicked.connect(self.accept)
        layout.addLayout(_buttons(cancel, confirm))


class RemovedGamesDialog(QDialog):
    """Kaldırılan oyunları listeler; seçileni kütüphaneye geri getirir."""

    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self._db = db
        self.changed = False
        self.setWindowTitle(tr("Kaldırılan oyunlar"))
        self.resize(540, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)

        info = QLabel(tr("Geri getirdiğin oyun kütüphanede yeniden görünür ve yeniden izlenir."))
        info.setObjectName("muted")
        info.setWordWrap(True)
        layout.addWidget(info)

        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(lambda _item: self._restore())
        layout.addWidget(self._list, 1)
        self._empty = QLabel(tr("Kaldırılmış oyun yok."))
        self._empty.setObjectName("muted")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._empty)

        self._restore_btn = QPushButton(tr("Geri getir"))
        self._restore_btn.clicked.connect(self._restore)
        close = QPushButton(tr("Kapat"))
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        layout.addLayout(_buttons(self._restore_btn, close))
        self._reload()

    def _reload(self) -> None:
        self._list.clear()
        for game in self._db.list_removed_games():
            text = f"{game.name}  ·  {game.source_label}"
            if not game.installed:
                text += tr("  ·  bilgisayarda bulunamadı")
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
        self.setWindowTitle(tr("Eklenen klasörler ve oyunlar"))
        self.resize(560, 360)

        layout = QVBoxLayout(self)
        info = QLabel(tr("Buradan kaldırdığın yollardaki oyunlar kütüphaneden çıkar. Dosyaların silinmez."))
        info.setObjectName("muted")
        info.setWordWrap(True)
        layout.addWidget(info)

        self._list = QListWidget()
        layout.addWidget(self._list, 1)

        remove = QPushButton(tr("Seçileni kaldır"))
        remove.clicked.connect(self._remove_selected)
        close = QPushButton(tr("Kapat"))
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


class GameOptionsDialog(QDialog):
    """Oyun başına ayarlar: ad, başlatma bağımsız değişkenleri, yönetici olarak
    çalıştırma ve Oyun Modu."""

    def __init__(self, game: Game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setWindowTitle(tr('Oyun ayarları: {name}').format(name=game.name))
        self.setMinimumWidth(600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        def heading(text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("cardTitle")
            return label

        def note(text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("muted")
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            return label

        layout.addWidget(heading(tr("Ad")))
        self.name = QLineEdit(game.custom_name)
        self.name.setPlaceholderText(game.original_name or game.name)
        layout.addWidget(self.name)
        layout.addWidget(note(tr("Boş bırakırsan bulunan ad kullanılır.")))

        layout.addSpacing(6)
        layout.addWidget(heading(tr("Başlatma")))
        self.args = QLineEdit(game.custom_args)
        self.args.setPlaceholderText(tr("ör. -windowed -nointro"))
        self.admin = QCheckBox(tr("Yönetici olarak çalıştır"))
        self.admin.setChecked(game.run_as_admin)
        if game.launches_exe:
            layout.addWidget(QLabel(tr("Ek bağımsız değişkenler")))
            layout.addWidget(self.args)
            if game.launch_args:
                layout.addWidget(note(tr('{source_label} kaydından gelenler: {launch_args}').format(
                        source_label=game.source_label, launch_args=game.launch_args)))
            layout.addWidget(self.admin)
        else:
            self.args.setEnabled(False)
            self.admin.setEnabled(False)
            layout.addWidget(note(
                tr('Bu oyun {source_label} üzerinden başlatılıyor. Başlatma seçeneklerini {source_label} '
                   'içindeki oyun özelliklerinden değiştirebilirsin.').format(
                           source_label=game.source_label)))
            if game.custom_args or game.run_as_admin:
                old = ", ".join(filter(None, [game.custom_args and f"\"{game.custom_args}\"",
                                              game.run_as_admin and tr("yönetici olarak çalıştırma")]))
                layout.addWidget(note(
                    tr('Bu oyunu daha önce elle eklediğinde girdiğin ayarlar ({old}) artık kullanılmıyor; '
                       "gerekirse {source_label}'da aynısını ayarla.").format(
                               old=old, source_label=game.source_label)))

        self.game_mode = QCheckBox(tr("Oyun Modu açıksa bu oyunda uygula"))
        self.game_mode.setChecked(game.use_game_mode)
        layout.addWidget(self.game_mode)

        layout.addSpacing(6)
        layout.addWidget(heading(tr("Bilgi")))
        details = [tr("Kaynak: {source}").format(source=game.source_label)]
        if game.install_dir:
            details.append(tr('Klasör: {install_dir}').format(install_dir=game.install_dir))
        if game.exe_path:
            details.append(tr("Dosya: {exe_path}").format(exe_path=game.exe_path))
        layout.addWidget(note("\n".join(details)))

        cancel = QPushButton(tr("Vazgeç"))
        cancel.clicked.connect(self.reject)
        save = QPushButton(tr("Kaydet"))
        save.setObjectName("primary")
        save.clicked.connect(self.accept)
        layout.addSpacing(6)
        layout.addLayout(_buttons(cancel, save))

    def save_to(self, db: Database) -> None:
        name = self.name.text().strip()
        db.rename_game(self.game.id, "" if name == self.game.original_name else name)
        db.set_launch_options(self.game.id, self.args.text(), self.admin.isChecked(),
                              self.game_mode.isChecked())
