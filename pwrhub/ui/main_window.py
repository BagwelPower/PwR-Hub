"""Ana pencere: üst çubuk ve üç sayfa (Kütüphane, İstatistikler, Optimizasyon).

Kütüphane sayfasında kaynak/favori filtresi, üstte gerektiğinde güncelleme
bildirimi şeridi vardır.

Pencere kapatıldığında uygulama sistem tepsisinde çalışmaya devam eder;
böylece oyun oturumları pencere açık olmasa da kaydedilir."""

from __future__ import annotations

import shutil
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QModelIndex, QPoint, Qt, QThread, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pwrhub import __version__, config, launcher, reminder, report, selfupdate, stats, updater
from pwrhub.db import Database
from pwrhub.i18n import percent as percent_text
from pwrhub.i18n import tr
from pwrhub.library import refresh_library
from pwrhub.models import SOURCE_LABELS, Game
from pwrhub.ui import style
from pwrhub.ui.background import BackgroundJob, ProgressJob
from pwrhub.ui.covers import CoverCache
from pwrhub.ui.game_dialog import GameDialog
from pwrhub.ui.game_grid import (
    FILTER_OPTIONS,
    GAME_ROLE,
    SORT_OPTIONS,
    GameCardDelegate,
    GameFilterProxy,
    GameGridView,
    GameListModel,
    matches_filter,
)
from pwrhub.ui.icon import app_icon, logo_pixmap
from pwrhub.ui.library_dialogs import (
    GameOptionsDialog,
    ManualPathsDialog,
    RemovedGamesDialog,
    RemoveGameDialog,
)
from pwrhub.ui.monitor_thread import MonitorThread
from pwrhub.ui.optimize_page import OptimizePage
from pwrhub.ui.settings_dialog import KEY_CLOSE_TO_TRAY, KEY_SHOW_REPORT, SettingsDialog
from pwrhub.ui.stats_page import StatsPage

# Aynı oyuna art arda tıklanırsa ikinci kez başlatmamak için bekleme (saniye).
_LAUNCH_COOLDOWN = 4.0


def scan_library(db_path: Path) -> None:
    """Kütüphaneyi tarar (arka plan iş parçacığında çalışır).

    SQLite bağlantıları iş parçacığına özeldir; burada ayrı bağlantı açılır.
    """
    db = Database(db_path)
    try:
        refresh_library(db)
    finally:
        db.close()


def recent_games(games: list[Game], limit: int = 5) -> list[Game]:
    """En son oynanan (ya da PwR Hub'dan başlatılan) oyunlar, yeniden eskiye."""
    played = [g for g in games if g.last_activity]
    return sorted(played, key=lambda g: g.last_activity, reverse=True)[:limit]


class Banner(QFrame):
    """Pencerenin üstünde, kapatılabilen bilgi şeridi (güncelleme bildirimi vb.)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("banner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 10, 10)
        layout.setSpacing(10)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setOpenExternalLinks(True)
        layout.addWidget(self.text, 1)
        self.yes = QPushButton()
        self.yes.setObjectName("primary")
        self.no = QPushButton()
        layout.addWidget(self.yes)
        layout.addWidget(self.no)
        self._wired = False   # düğmelere daha önce bir işlev bağlandı mı
        self.hide()

    def ask(self, text: str, yes: str, no: str, on_yes, on_no=None) -> None:
        """Şeridi gösterir; düğmeye basılınca ilgili işlev çalışır ve şerit kapanır."""
        self.text.setText(text)
        self.yes.setText(yes)
        self.no.setText(no)
        self.yes.show()
        self.no.show()
        for button, action in ((self.yes, on_yes), (self.no, on_no)):
            if self._wired:
                button.clicked.disconnect()   # önceki soruya ait işlevi bırak
            button.clicked.connect(lambda _checked=False, a=action: (self.hide(), a and a()))
        self._wired = True
        self.show()

    def message(self, text: str, button: str, action) -> None:
        """Tek düğmeli (ya da düğmesiz) bilgi şeridi; düğmeye basılınca şerit
        kapanmaz, yalnızca işlev çalışır (ör. indirmeyi durdurma)."""
        self.text.setText(text)
        self.yes.hide()
        self.no.setVisible(bool(button))
        self.no.setText(button)
        if self._wired:
            self.yes.clicked.disconnect()
            self.no.clicked.disconnect()
        self.yes.clicked.connect(lambda _checked=False: None)
        self.no.clicked.connect(lambda _checked=False, a=action: a and a())
        self._wired = True
        self.show()


class MainWindow(QMainWindow):
    def __init__(self, db: Database, db_path: Path):
        super().__init__()
        self._db = db
        self._db_path = db_path
        self._scan_thread: BackgroundJob | None = None
        self._rescan_requested = False
        self._last_launch: dict[int, float] = {}
        self._filter = "all"
        self._update_thread: BackgroundJob | None = None
        self._download: ProgressJob | None = None   # süren güncelleme indirmesi
        self._download_cancelled = False
        self._breaks: dict[int, float] = {}     # oturum -> son mola hatırlatmasının dakikası
        self._monitor: MonitorThread | None = None
        self._running: set[int] = set()       # şu an açık olan oyunlar
        self._dialogs: list[GameDialog] = []  # açık ayrıntı pencereleri
        self._tray: QSystemTrayIcon | None = None
        self._quitting = False                # gerçekten çıkılıyor mu (tepsiye küçülmek yerine)
        self._pending_report: tuple[int, int] | None = None   # pencere gizliyken biten oturum
        self.setWindowIcon(app_icon())

        self.setWindowTitle("PwR Hub")
        self.resize(1180, 760)
        self.setMinimumSize(640, 480)

        self._covers = CoverCache()
        self._model = GameListModel(self)
        self._proxy = GameFilterProxy(self)
        self._proxy.setSourceModel(self._model)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 16, 20, 10)
        layout.setSpacing(12)
        layout.addLayout(self._build_top_bar())
        self._banner = Banner()
        layout.addWidget(self._banner)

        # Izgara ile "boş kütüphane" ekranı arasında geçiş
        self._stack = QStackedWidget()
        self._grid = GameGridView()
        self._grid.setModel(self._proxy)
        self._delegate = GameCardDelegate(self._covers, self._grid)
        self._grid.setItemDelegate(self._delegate)
        self._grid.clicked.connect(self._on_game_clicked)       # tek tıkla başlat
        self._grid.activated.connect(self._on_game_clicked)     # Enter ile başlat
        self._grid.customContextMenuRequested.connect(self._show_context_menu)
        self._stack.addWidget(self._grid)
        self._stack.addWidget(self._build_empty_page())

        # Kütüphane sayfası: filtre çubuğu + ızgara
        library = QWidget()
        library_layout = QVBoxLayout(library)
        library_layout.setContentsMargins(0, 0, 0, 0)
        library_layout.setSpacing(10)
        library_layout.addLayout(self._build_filter_bar())
        library_layout.addWidget(self._stack, 1)

        # Kütüphane ile İstatistikler sayfası arasında geçiş
        self._stats = StatsPage(self._db)
        self._stats.gameRequested.connect(self._open_game_by_id)
        self._pages = QStackedWidget()
        self._pages.addWidget(library)
        self._pages.addWidget(self._stats)
        self._optimize = OptimizePage(self._db)
        self._pages.addWidget(self._optimize)
        layout.addWidget(self._pages, 1)

        self._status = QLabel()
        self._status.setObjectName("status")
        layout.addWidget(self._status)
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._show_counts)

        # Klavye kısayolları
        QShortcut(QKeySequence.StandardKey.Find, self, activated=self._focus_search)
        QShortcut(QKeySequence(Qt.Key.Key_F5), self, activated=self.start_scan)
        for page in range(3):
            QShortcut(QKeySequence(f"Ctrl+{page + 1}"), self, activated=lambda p=page: self._show_page(p))
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings)
        QShortcut(QKeySequence(Qt.Key.Key_F2), self, activated=lambda: self._on_selected(self._open_options))
        # Delete yalnızca ızgara odaktayken: arama kutusunda yazarken oyun kaldırılmasın.
        QShortcut(QKeySequence(Qt.Key.Key_Delete), self._grid, activated=lambda: self._on_selected(self._remove_game),
                  context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=lambda: self._on_selected(self._open_game))
        QShortcut(QKeySequence("Ctrl+D"), self,
                  activated=lambda: self._on_selected(lambda g: self._set_favorite(g, not g.favorite)))
        QShortcut(QKeySequence.StandardKey.ZoomIn, self, activated=lambda: self._step_card_size(1))
        QShortcut(QKeySequence.StandardKey.ZoomOut, self, activated=lambda: self._step_card_size(-1))

        # Kayıtlı kart boyutu
        saved_size = self._db.get_setting("card_size", "medium")
        self._card_size = saved_size if saved_size in self._size_actions else "medium"
        self._set_card_size(self._card_size)

        # Önce veritabanındaki son bilinen kütüphaneyi göster, sonra arka planda tara.
        self.reload_games()
        self.start_scan()
        self.start_monitor()
        self.setup_tray()
        # Mola hatırlatıcısı dakikada bir bakar (kapalıysa hiçbir şey yapmaz).
        self._break_timer = QTimer(self)
        self._break_timer.setInterval(60_000)
        self._break_timer.timeout.connect(self.check_breaks)
        self._break_timer.start()

        # Güncelleme denetimi açılıştan biraz sonra (açılışı yavaşlatmasın).
        QTimer.singleShot(6000, self.check_for_updates)
        # Uygulama günlerce tepside açık kalabilir; yeni sürüm yine de fark edilsin.
        self._update_timer = QTimer(self)
        self._update_timer.timeout.connect(self.check_for_updates)
        self._update_timer.start(60 * 60 * 1000)

    # ------------------------------------------------------------ arayüz kurulumu

    def _build_top_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setSpacing(10)

        logo = QLabel()
        logo.setPixmap(logo_pixmap(64))
        logo.setScaledContents(True)
        logo.setFixedSize(32, 32)
        bar.addWidget(logo)
        title = QLabel("PwR Hub")
        title.setObjectName("title")
        bar.addWidget(title)
        bar.addSpacing(10)

        # Sayfa düğmeleri
        nav = QButtonGroup(self)
        for page, text in enumerate((tr("Kütüphane"), tr("İstatistikler"), tr("Optimizasyon"))):
            button = QPushButton(text)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.setChecked(page == 0)
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda _checked, p=page: self._show_page(p))
            nav.addButton(button, page)
            bar.addWidget(button)
        self._nav = nav
        bar.addSpacing(10)

        # Yalnızca Kütüphane sayfasında görünen araçlar
        self._library_tools = QWidget()
        tools = QHBoxLayout(self._library_tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.setSpacing(10)
        outer = bar
        outer.addWidget(self._library_tools, 1)
        outer.addStretch(0)   # araçlar gizlenince düğmeler sola yaslı kalsın
        bar = tools

        self._search = QLineEdit()
        self._search.setPlaceholderText(tr("Oyun ara…"))
        self._search.setClearButtonEnabled(True)
        self._search.setMaximumWidth(380)
        self._search.textChanged.connect(self._on_search_changed)
        bar.addWidget(self._search, 1)
        bar.addStretch(1)

        self._sort = QComboBox()
        for key, label in SORT_OPTIONS:
            self._sort.addItem(tr(label), key)
        self._sort.currentIndexChanged.connect(
            lambda _i: self._proxy.set_sort_key(self._sort.currentData())
        )
        bar.addWidget(self._sort)

        self._refresh_btn = QPushButton(tr("Yenile"))
        self._refresh_btn.setToolTip(tr("Kütüphaneyi yeniden tara (F5)"))
        self._refresh_btn.clicked.connect(self.start_scan)
        bar.addWidget(self._refresh_btn)

        add_btn = QToolButton()
        add_btn.setText(tr("+ Oyun ekle"))
        add_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        add_menu = QMenu(add_btn)
        add_menu.addAction(tr("Oyun klasörü ekle…"), self._add_folder)
        add_menu.addAction(tr("Tek bir oyun (.exe) ekle…"), self._add_exe)
        add_menu.addSeparator()
        add_menu.addAction(tr("Eklenenleri yönet…"), self._manage_paths)
        add_btn.setMenu(add_menu)
        bar.addWidget(add_btn)

        more_btn = QToolButton()
        more_btn.setText("⋯")
        more_btn.setToolTip(tr("Diğer seçenekler"))
        more_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more_menu = QMenu(more_btn)
        more_menu.addAction(tr("Ayarlar…"), self.open_settings)
        more_menu.addAction(tr("Kaldırılan oyunlar…"), self._open_removed)
        size_menu = more_menu.addMenu(tr("Kart boyutu"))
        self._size_actions = {}
        for key, label, _scale in style.CARD_SIZES:
            action = size_menu.addAction(tr(label), lambda k=key: self._set_card_size(k))
            action.setCheckable(True)
            self._size_actions[key] = action
        more_menu.addSeparator()
        more_menu.addAction(tr("PwR Hub'dan çık"), self.quit)
        more_btn.setMenu(more_menu)
        bar.addWidget(more_btn)
        return outer

    def _build_filter_bar(self) -> QHBoxLayout:
        """Tümü / Favoriler / Steam / Epic / Elle eklenen düğmeleri (sayılarıyla)."""
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self._filter_group = QButtonGroup(self)
        self._filter_buttons: dict[str, QPushButton] = {}
        for key, label in FILTER_OPTIONS:
            button = QPushButton(tr(label))
            button.setObjectName("segment")
            button.setCheckable(True)
            button.setChecked(key == self._filter)
            button.clicked.connect(lambda _checked, k=key: self._set_filter(k))
            self._filter_group.addButton(button)
            self._filter_buttons[key] = button
            bar.addWidget(button)
        bar.addStretch(1)
        return bar

    def _set_card_size(self, key: str) -> None:
        """Kart boyutunu değiştirir ve tercihi saklar."""
        self._card_size = key
        self._db.set_setting("card_size", key)
        for k, action in self._size_actions.items():
            action.setChecked(k == key)
        self._delegate.scale = style.card_scale(key)
        self._covers.clear()
        self._grid.doItemsLayout()   # ızgarayı yeni boyutla yeniden diz
        self._grid.viewport().update()

    def _step_card_size(self, step: int) -> None:
        keys = [k for k, _label, _scale in style.CARD_SIZES]
        index = min(max(keys.index(self._card_size) + step, 0), len(keys) - 1)
        self._set_card_size(keys[index])

    def _focus_search(self) -> None:
        self._show_page(0)
        self._search.setFocus()
        self._search.selectAll()

    def _set_filter(self, key: str) -> None:
        self._filter = key
        self._filter_buttons[key].setChecked(True)
        self._proxy.set_filter(key)
        self._update_view_state()

    def _update_filter_counts(self, games: list[Game]) -> None:
        for key, label in FILTER_OPTIONS:
            count = sum(1 for g in games if matches_filter(g, key))
            button = self._filter_buttons[key]
            button.setText(f"{tr(label)}  {count}")
            # Hiç oyunu olmayan kaynak düğmesi gösterilmez (Tümü ve Favoriler hep görünür).
            button.setVisible(count > 0 or key in ("all", "favorites") or key == self._filter)

    def open_settings(self) -> None:
        dialog = SettingsDialog(self._db, self)
        dialog.libraryChanged.connect(self.start_scan)
        dialog.updateCheckRequested.connect(lambda: self.check_for_updates(manual=True))
        dialog.exec()

    def _open_removed(self) -> None:
        dialog = RemovedGamesDialog(self._db, self)
        dialog.exec()
        if dialog.changed:
            self._library_changed()

    def _library_changed(self) -> None:
        """Kütüphane listesi değişti: ızgarayı ve izlemeyi güncelle."""
        self.reload_games()
        if self._monitor is not None:
            self._monitor.request_reload()

    # ------------------------------------------------------ güncelleme denetimi

    def check_for_updates(self, manual: bool = False) -> None:
        """Zamanı geldiyse GitHub'da yeni sürüm var mı diye bakar. Açılışta ve
        uygulama açık kaldıkça saatte bir çağrılır; asıl sıklığı updater belirler.
        `manual`: kullanıcı Ayarlar'dan istedi; zamana bakılmaz, sonuç söylenir."""
        if self._update_thread is not None or self._download is not None:
            return
        if not manual and not updater.is_due(self._db):
            return
        # GitHub'daki en son sürüm arka planda sorulur (ağ yavaşsa arayüz beklemez).
        self._update_thread = BackgroundJob(updater.fetch_release, "surum-denetimi", self)
        self._update_thread.done.connect(lambda release: self._on_update_result(release, manual))
        self._update_thread.start()

    def _on_update_result(self, release, manual: bool = False) -> None:
        if self._update_thread is not None:
            self._update_thread.deleteLater()
        self._update_thread = None
        if isinstance(release, str):
            release = selfupdate.Release(release) if release else None
        if release is None:
            if manual:
                QMessageBox.information(self, tr("Güncelleme denetimi"),
                                        tr("GitHub'a ulaşılamadı. İnternet bağlantını denetleyip yeniden dene."))
            return   # ulaşılamadı; bir sonraki denetimde yeniden denenir
        updater.mark_checked(self._db)
        if not updater.is_newer(release.tag):
            if manual:
                QMessageBox.information(self, tr("Güncelleme denetimi"),
                                        tr("En güncel sürümü kullanıyorsun ({version}).").format(version=__version__))
            return
        self._offer_update(release)
        if updater.should_notify(self._db, release.tag) and self._tray is not None:
            self._tray.showMessage(tr("PwR Hub güncellemesi var"),
                                   tr("{latest} sürümü yayınlandı. Ayrıntılar için PwR Hub'ı aç.").format(
                                           latest=release.tag))

    def _offer_update(self, release) -> None:
        page = updater.release_page(release.tag)
        text = tr('Yeni sürüm çıktı: <b>PwR Hub {latest}</b>').format(latest=release.tag)
        text += f" · <a href='{page}' style='color:{style.ACCENT}'>{tr('Neler yeni?')}</a>"
        kind = selfupdate.install_kind()
        asset = selfupdate.asset_for(release, kind)
        if asset is None:
            # Kaynak koddan çalışıyor ya da sürümde uygun dosya yok: sayfayı aç.
            self._banner.ask(text, tr("İndirme sayfasını aç"), tr("Sonra"),
                             lambda: QDesktopServices.openUrl(QUrl(page)))
            return
        self._banner.ask(text, tr("Güncelle"), tr("Sonra"),
                         lambda: self._start_update(release, asset, kind))

    def _start_update(self, release, asset, kind: str) -> None:
        if self._running and QMessageBox.question(
                self, tr("Güncellensin mi?"),
                tr("Şu an bir oyun açık. Güncelleme için PwR Hub kapanıp yeniden açılır; oyun "
                   "kapanmaz ama oturumun kalanı kaydedilmez. Şimdi güncellensin mi?")
        ) != QMessageBox.StandardButton.Yes:
            self._offer_update(release)
            return
        self._download_cancelled = False

        def job(report):
            try:
                return selfupdate.download(asset, selfupdate.download_dir(), report,
                                           lambda: self._download_cancelled)
            except selfupdate.UpdateCancelled:
                return None
            except selfupdate.UpdateError as exc:
                return exc

        title = tr("PwR Hub {latest} indiriliyor…").format(latest=release.tag)
        self._banner.message(title, tr("Vazgeç"), self._cancel_download)
        self._download = ProgressJob(job, "guncelleme-indirme", self)
        self._download.progress.connect(
            lambda percent: self._banner.text.setText(f"{title} {percent_text(percent)}"))
        self._download.done.connect(lambda result: self._on_downloaded(release, kind, result))
        self._download.start()

    def _cancel_download(self) -> None:
        self._download_cancelled = True

    def _on_downloaded(self, release, kind: str, result) -> None:
        if self._download is not None:
            self._download.deleteLater()
        self._download = None
        if result is None:
            if not self._download_cancelled:
                self._show_update_error(release, tr("Güncelleme indirilemedi."))
            else:
                self._offer_update(release)
            return
        if isinstance(result, Exception):
            self._show_update_error(release, str(result))
            return
        try:
            selfupdate.apply(result, kind)
        except (selfupdate.UpdateError, OSError) as exc:
            self._show_update_error(release, str(exc))
            return
        self._banner.message(tr("Güncelleniyor; PwR Hub birkaç saniye içinde yeniden açılacak…"), "", None)
        QTimer.singleShot(500, self.quit)

    def _show_update_error(self, release, message: str) -> None:
        self._banner.ask(message, tr("İndirme sayfasını aç"), tr("Kapat"),
                         lambda: QDesktopServices.openUrl(QUrl(updater.release_page(release.tag))))

    # ------------------------------------------------------ sistem tepsisi

    def setup_tray(self) -> None:
        """Saatin yanındaki bildirim alanına PwR Hub simgesini ekler."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self._tray = QSystemTrayIcon(app_icon(), self)
        self._tray.setToolTip("PwR Hub")
        menu = QMenu(self)
        menu.aboutToShow.connect(lambda m=menu: self._fill_tray_menu(m))
        self._fill_tray_menu(menu)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.messageClicked.connect(self.show_window)
        self._tray.show()

    def _fill_tray_menu(self, menu: QMenu) -> None:
        """Tepsi menüsü: son oynanan oyunları tek tıkla başlatma + göster/çık."""
        menu.clear()
        recent = recent_games(self._db.list_games())
        if recent:
            title = menu.addAction(tr("Son oynananlar"))
            title.setEnabled(False)
            for game in recent:
                # "&" Qt menülerinde kısayol işaretidir; adda görünsün diye ikilenir.
                menu.addAction(f"▶  {game.name.replace('&', '&&')}", lambda g=game: self._launch_by_id(g.id))
            menu.addSeparator()
        menu.addAction(tr("PwR Hub'ı göster"), self.show_window)
        menu.addAction(tr("Ayarlar…"), lambda: (self.show_window(), self.open_settings()))
        menu.addSeparator()
        menu.addAction(tr("Çıkış"), self.quit)

    @property
    def has_tray(self) -> bool:
        return self._tray is not None

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def show_window(self) -> None:
        """Pencereyi öne getirir; gizliyken biten oturumun raporu varsa açar."""
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.reload_games()
        if self._pages.currentIndex() == 1:
            self._stats.refresh()
        if self._pending_report is not None:
            game_id, session_id = self._pending_report
            self._pending_report = None
            game = self._db.get_game(game_id)
            if game:
                self._open_game(game, session_id)

    def quit(self) -> None:
        """Uygulamadan gerçekten çıkar (tepsiye küçülmez)."""
        self._quitting = True
        self.close()

    def _show_page(self, page: int) -> None:
        self._pages.setCurrentIndex(page)
        self._nav.button(page).setChecked(True)
        self._library_tools.setVisible(page == 0)
        if page == 1:
            self._stats.refresh()

    def _build_empty_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)

        self._empty_title = QLabel()
        self._empty_title.setObjectName("emptyTitle")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_text = QLabel()
        self._empty_text.setObjectName("muted")
        self._empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_text.setWordWrap(True)
        self._empty_add = QPushButton(tr("Oyun klasörü ekle"))
        self._empty_add.setObjectName("primary")
        self._empty_add.clicked.connect(self._add_folder)

        layout.addWidget(self._empty_title)
        layout.addWidget(self._empty_text)
        layout.addSpacing(8)
        layout.addWidget(self._empty_add, 0, Qt.AlignmentFlag.AlignCenter)
        return page

    # ------------------------------------------------------------------ veri

    def reload_games(self) -> None:
        """Oyunları veritabanından okuyup ızgarayı yeniler."""
        games = self._db.list_games()
        self._model.set_games(games)
        self._update_filter_counts(games)
        self._model.set_running(self._running)
        self._update_view_state()
        if not self._status_timer.isActive():
            self._show_counts()

    def start_scan(self) -> None:
        """Arka planda kütüphane taraması başlatır."""
        if self._scan_thread is not None:
            # Tarama sürerken yeni istek gelirse bitince bir kez daha tara.
            self._rescan_requested = True
            return
        self._refresh_btn.setEnabled(False)
        self._refresh_btn.setText(tr("Taranıyor…"))
        db_path = self._db_path
        self._scan_thread = BackgroundJob(lambda: scan_library(db_path), "kutuphane-taramasi", self)
        self._scan_thread.done.connect(lambda _result: self._on_scan_done())
        self._scan_thread.start()
        self._update_view_state()

    def _on_scan_done(self) -> None:
        if self._scan_thread is not None:
            self._scan_thread.deleteLater()
        self._scan_thread = None
        self._refresh_btn.setEnabled(True)
        self._refresh_btn.setText(tr("Yenile"))
        self._covers.clear()
        self.reload_games()
        if self._monitor is not None:
            self._monitor.request_reload()   # yeni bulunan oyunlar da izlensin
        if self._rescan_requested:
            self._rescan_requested = False
            self.start_scan()

    # ------------------------------------------------- oturum takibi (izleme)

    def start_monitor(self) -> None:
        """Oyun oturumlarını ve performansı kaydeden arka plan izlemesini başlatır."""
        self._monitor = MonitorThread(self._db_path, self)
        self._monitor.sessionStarted.connect(self._on_session_started)
        self._monitor.sessionEnded.connect(self._on_session_ended)
        self._monitor.alertRaised.connect(self._on_alert)
        # Düşük öncelik: ölçüm, oyunun işlemci zamanını hiçbir zaman kapmasın.
        self._monitor.start(QThread.Priority.LowPriority)

    def _on_alert(self, title: str, text: str) -> None:
        """Oyun sırasında uyarı: Windows bildirimi (pencere açık olsa da oyun öndedir)."""
        if self._tray is not None:
            self._tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Warning, 10_000)
        self._flash_status(f"{title}. {text}", 15_000)

    def _on_session_started(self, game_id: int) -> None:
        self._running.add(game_id)
        self._model.set_running(self._running)
        game = self._db.get_game(game_id)
        if game:
            self._flash_status(tr('{name} oynanıyor; oturum ve performans kaydediliyor.').format(
                    name=game.name), 8000)

    def check_breaks(self, now: datetime | None = None) -> None:
        """Uzun süredir açık oyunlar için mola hatırlatması gönderir."""
        every = reminder.interval(self._db)
        if not every:
            return
        now = now or datetime.now()
        active_sessions: set[int] = set()
        for game_id in list(self._running):
            session = self._db.last_session(game_id)
            game = self._db.get_game(game_id)
            if session is None or game is None:
                continue
            elapsed = (now - session.started_at).total_seconds() / 60
            active_sessions.add(session.id)
            # Oturuma göre tutulur: oyun çöküp hemen yeniden açılırsa oturum
            # devam eder ve aynı hatırlatma tekrar gönderilmez.
            mark = reminder.due(elapsed, every, self._breaks.get(session.id, 0))
            if mark is None:
                continue
            self._breaks[session.id] = mark
            title, text = reminder.message(game.name, elapsed)
            if self._tray is not None:
                self._tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Information, 10_000)
            else:
                self._flash_status(f"{title}. {text}", 15_000)
        # Kayıtlar birikince bitmiş oturumlarınkini bırak. Her dakika silinmez: oyun
        # çöküp hemen yeniden açılırsa oturum devam eder ve kayıt gerekir.
        if len(self._breaks) > 50:
            self._breaks = {sid: mark for sid, mark in self._breaks.items() if sid in active_sessions}

    def _on_session_ended(self, game_id: int, session_id: int) -> None:
        self._running.discard(game_id)
        self.reload_games()
        if self._pages.currentIndex() == 1:
            self._stats.refresh()
        if session_id < 0:
            return   # çok kısa oturum, kaydedilmedi
        game = self._db.get_game(game_id)
        session = self._db.get_session(session_id)
        if game and session:
            length = stats.format_duration(session.duration_s)
            self._flash_status(tr('{name} oturumu kaydedildi ({length}).').format(
                    name=game.name, length=length), 8000)
            if not self._db.get_flag(KEY_SHOW_REPORT, True):
                return   # kullanıcı oyun sonu raporunu kapattı
            if self.isVisible():
                self._open_game(game, session_id)   # oyun bitince raporu göster
            else:
                # Pencere tepside: bildirim göster, rapor pencere açılınca gelsin.
                self._pending_report = (game_id, session_id)
                if self._tray is not None:
                    text = tr('{length} oynadın.').format(length=length)
                    if session.strain_score is not None:
                        label, _level = report.score_level(session.strain_score)
                        text += tr(' Zorlanma notu: {strain_score} ({label}).').format(
                                strain_score=session.strain_score, label=label)
                    self._tray.showMessage(tr('{name} oturumu kaydedildi').format(name=game.name),
                                           text + tr(" Raporu görmek için tıkla."))

    def _open_game_by_id(self, game_id: int) -> None:
        game = self._db.get_game(game_id)
        if game:
            self._open_game(game)

    def _open_game(self, game: Game, session_id: int | None = None) -> None:
        """Oyunun istatistik ve performans penceresini açar (ana pencereyi kilitlemez)."""
        dialog = GameDialog(self._db, game, session_id, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.playRequested.connect(self._launch_by_id)
        dialog.folderRequested.connect(lambda game_id: self._with_game(game_id, self._open_folder))
        dialog.optionsRequested.connect(lambda game_id: self._with_game(game_id, self._open_options))
        self._dialogs.append(dialog)
        dialog.finished.connect(lambda _result, d=dialog: self._dialogs.remove(d))
        dialog.show()

    def _update_view_state(self) -> None:
        """Izgarayı mı yoksa açıklama ekranını mı göstereceğine karar verir."""
        if self._proxy.rowCount() > 0:
            self._stack.setCurrentIndex(0)
            return
        searching = bool(self._search.text().strip()) and self._model.rowCount() > 0
        if searching:
            self._empty_title.setText(tr("Aramanla eşleşen oyun yok"))
            self._empty_text.setText(tr("Farklı bir ad yazmayı dene."))
        elif self._scan_thread is not None:
            self._empty_title.setText(tr("Oyunların aranıyor…"))
            self._empty_text.setText(tr("Bilgisayarındaki oyun mağazalarına (Steam, Epic, Xbox, Riot ve diğerleri) "
                                        "bakılıyor."))
        else:
            self._empty_title.setText(tr("Henüz oyun bulunamadı"))
            self._empty_text.setText(
                tr("Steam, Epic, GOG, Ubisoft, EA app, Battle.net, Xbox, Riot, Rockstar ve Amazon "
                "oyunları kendiliğinden bulunur.\n"
                "Başka bir yerdeki oyunların için oyun klasörünü ekleyebilirsin.")
            )
        self._empty_add.setVisible(not searching and self._scan_thread is None)
        self._stack.setCurrentIndex(1)

    def _show_counts(self) -> None:
        games = [self._model.index(r).data(GAME_ROLE) for r in range(self._model.rowCount())]
        if not games:
            self._status.setText("")
            return
        parts = [tr("{count} oyun").format(count=len(games))]
        for source, label in SOURCE_LABELS.items():
            count = sum(1 for g in games if g.source == source)
            if count:
                parts.append(f"{tr(label)}: {count}")
        self._status.setText("  ·  ".join(parts))

    def _flash_status(self, text: str, msec: int = 4000) -> None:
        """Alt satırda kısa süreli bilgi mesajı gösterir."""
        self._status.setText(text)
        self._status_timer.start(msec)

    # ------------------------------------------------------------- olaylar

    def _on_search_changed(self, text: str) -> None:
        self._proxy.set_query(text)
        self._update_view_state()

    def _on_game_clicked(self, index: QModelIndex) -> None:
        game: Game | None = index.data(GAME_ROLE)
        if game is not None:
            self._launch(game)

    def _launch(self, game: Game) -> None:
        now = time.monotonic()
        if now - self._last_launch.get(game.id, 0.0) < _LAUNCH_COOLDOWN:
            return  # çift tıklama / sabırsız tıklama: ikinci kez başlatma
        self._last_launch[game.id] = now
        try:
            launcher.launch(game)
        except launcher.LaunchCancelled:
            self._last_launch.pop(game.id, None)   # kullanıcı izin vermedi: başlatılmış sayma
            return
        except launcher.LaunchError as exc:
            self._last_launch.pop(game.id, None)
            QMessageBox.warning(self, tr("Oyun başlatılamadı"), str(exc))
            return
        game.last_launched_at = self._db.mark_launched(game.id)
        # "Son açılan" sıralaması güncellensin. Tıklama olayı bitmeden yeniden
        # sıralamak elimizdeki satır bilgisini geçersiz kılacağı için erteliyoruz.
        QTimer.singleShot(0, self._proxy.invalidate)
        self._flash_status(tr('{name} başlatılıyor…').format(name=game.name))

    def _show_context_menu(self, pos: QPoint) -> None:
        index = self._grid.indexAt(pos)
        game: Game | None = index.data(GAME_ROLE) if index.isValid() else None
        if game is None:
            return
        menu = QMenu(self)
        menu.addAction(tr("Oyna"), lambda: self._launch(game))
        menu.addAction(tr("İstatistikler ve performans"), lambda: self._open_game(game))
        menu.addAction(tr("Oyun klasörünü aç"), lambda: self._open_folder(game))
        menu.addSeparator()
        if game.favorite:
            menu.addAction(tr("Favorilerden çıkar"), lambda: self._set_favorite(game, False))
        else:
            menu.addAction(tr("Favorilere ekle"), lambda: self._set_favorite(game, True))
        menu.addAction(tr("Oyun ayarları…"), lambda: self._open_options(game))
        menu.addAction(tr("Kapak resmi seç…"), lambda: self._choose_cover(game))
        if game.custom_cover:
            menu.addAction(tr("Seçilen kapağı kaldır"), lambda: self._set_cover(game, ""))
        menu.addSeparator()
        menu.addAction(tr("Kütüphaneden kaldır…"), lambda: self._remove_game(game))
        menu.exec(self._grid.viewport().mapToGlobal(pos))

    def _with_game(self, game_id: int, action) -> None:
        """Oyunu veritabanından güncel hâliyle alıp işlemi uygular."""
        game = self._db.get_game(game_id)
        if game is not None:
            action(game)

    def _launch_by_id(self, game_id: int) -> None:
        self._with_game(game_id, self._launch)

    def _open_options(self, game: Game) -> None:
        dialog = GameOptionsDialog(game, self)
        if dialog.exec() != GameOptionsDialog.DialogCode.Accepted:
            return
        dialog.save_to(self._db)
        renamed = self._db.get_game(game.id)
        for open_dialog in self._dialogs:   # açık oyun sayfasının başlığı da güncellensin
            open_dialog.set_game_name(game.id, renamed.name)
        self._covers.clear()   # kapaksız oyunların kartında ad yazıyor
        self._library_changed()
        self._flash_status(tr('{v} ayarları kaydedildi.').format(v=self._db.get_game(game.id).name))

    def _selected_game(self) -> Game | None:
        index = self._grid.currentIndex()
        return index.data(GAME_ROLE) if index.isValid() else None

    def _on_selected(self, action) -> None:
        """Klavye kısayolları için: seçili oyun varsa işlemi uygular."""
        game = self._selected_game()
        if game is not None and self._pages.currentIndex() == 0:
            action(game)

    def _open_folder(self, game: Game) -> None:
        try:
            launcher.open_install_dir(game)
        except (launcher.LaunchError, OSError) as exc:
            QMessageBox.warning(self, tr("Klasör açılamadı"), str(exc))

    def _set_favorite(self, game: Game, favorite: bool) -> None:
        self._db.set_favorite(game.id, favorite)
        self.reload_games()
        self._flash_status(tr('{name} favorilere eklendi.').format(name=game.name) if favorite
                           else tr('{name} favorilerden çıkarıldı.').format(name=game.name))

    def _remove_game(self, game: Game) -> None:
        dialog = RemoveGameDialog(game, self)
        if dialog.exec() != RemoveGameDialog.DialogCode.Accepted:
            return
        self._db.set_removed(game.id, True, delete_history=dialog.delete_history.isChecked())
        self._library_changed()
        if self._pages.currentIndex() == 1:
            self._stats.refresh()
        self._flash_status(tr('{name} kütüphaneden kaldırıldı. Geri getirmek için ⋯ → Kaldırılan oyunlar.').format(
                name=game.name), 6000)

    def _set_hidden(self, game: Game, hidden: bool) -> None:
        """Eski adı (0.1 sürümü); yalnızca uyumluluk için."""
        self._db.set_removed(game.id, hidden)
        self._library_changed()

    def _choose_cover(self, game: Game) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Kapak resmi seç"), "", "Resimler (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if not path:
            return
        # Resmi kendi veri klasörümüze kopyala; asıl dosya taşınsa da kapak kalır.
        target = config.covers_dir() / f"{game.id}_{int(time.time())}{Path(path).suffix.lower()}"
        try:
            shutil.copyfile(path, target)
        except OSError as exc:
            QMessageBox.warning(self, tr("Kapak ayarlanamadı"), str(exc))
            return
        self._set_cover(game, str(target))

    def _set_cover(self, game: Game, path: str) -> None:
        old = game.custom_cover
        self._db.set_custom_cover(game.id, path)
        # Eski kopyayı temizle (yalnızca bizim kapak klasörümüzdeyse).
        if old and Path(old).parent == config.covers_dir():
            Path(old).unlink(missing_ok=True)
        self.reload_games()

    def _add_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("Oyun klasörünü seç"))
        if path:
            self._db.add_manual_path(str(Path(path)), "folder")
            self._db.restore_manual_under(str(Path(path)))   # daha önce kaldırıldıysa geri gelsin
            self._flash_status(tr("Klasör eklendi, oyunlar aranıyor…"))
            self.start_scan()

    def _add_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Oyunun .exe dosyasını seç"), "", tr("Uygulamalar (*.exe);;Tüm dosyalar (*)")
        )
        if path:
            self._db.add_manual_path(str(Path(path)), "exe")
            self._db.restore_manual_under(str(Path(path)))
            self.start_scan()

    def _manage_paths(self) -> None:
        dialog = ManualPathsDialog(self._db, self)
        dialog.exec()
        if dialog.changed:
            self.start_scan()

    def closeEvent(self, event) -> None:
        # Pencere kapatılınca tepside çalışmaya devam et (oturumlar kaydedilsin).
        if (not self._quitting and self._tray is not None
                and self._db.get_flag(KEY_CLOSE_TO_TRAY, True)):
            event.ignore()
            self.hide()
            # Pencere görünmezken kapak resimlerini bellekte tutmaya gerek yok.
            self._covers.clear()
            if not self._db.get_flag("tray_hint_shown"):
                self._db.set_flag("tray_hint_shown", True)
                self._tray.showMessage(
                    tr("PwR Hub arka planda çalışıyor"),
                    tr("Oyun oturumların kaydedilmeye devam ediyor. Tamamen kapatmak için "
                    "bu simgeye sağ tıklayıp Çıkış'ı seç."),
                )
            return
        # Tarama sürüyorsa kısa bir süre bitmesini bekle (yarım yazma kalmasın).
        # Bitmezse beklemeyiz: arka plan işi süreçle birlikte güvenle sonlanır.
        if self._scan_thread is not None:
            self._scan_thread.wait(3000)
        # İzlemeyi durdur; süren oturum varsa son hâliyle kaydedilir.
        if self._monitor is not None:
            self._monitor.stop()
            self._monitor.wait(5000)
            self._monitor = None
        if self._tray is not None:
            self._tray.hide()
        super().closeEvent(event)
        QApplication.quit()
