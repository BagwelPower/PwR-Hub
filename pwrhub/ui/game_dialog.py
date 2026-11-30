"""Oyun ayrıntı penceresi: oynanma özeti, oturum listesi ve performans raporu."""

from __future__ import annotations

from datetime import datetime

import psutil
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pwrhub import report, stats
from pwrhub.db import Database
from pwrhub.i18n import percent, tr
from pwrhub.models import Game, Session
from pwrhub.ui import style
from pwrhub.ui.charts import BarChart, LineChart, ScoreChart
from pwrhub.ui.widgets import Card, StatTile, tile_row

_TABLE_ROWS = report.RESOURCES                        # tablodaki satırlar
_CHART_LINES = ("cpu", "mem", "disk", "gpu")          # grafikteki çizgiler


class ReportPanel(Card):
    """Seçilen oturumun performans raporu: not, yorumlar, tablo ve grafik."""

    def __init__(self, parent=None):
        super().__init__(tr("Performans raporu"), parent)
        self._report_text = ""
        self._copy = QPushButton(tr("Raporu kopyala"))
        self._copy.setToolTip(tr("Raporu düz metin olarak panoya kopyalar (forum, Discord vb. için)"))
        self._copy.clicked.connect(self._copy_report)
        self.header.addWidget(self._copy)

        # Zorlanma notu ve etiketi
        head = QHBoxLayout()
        head.setSpacing(14)
        self._score = QLabel()
        self._score.setObjectName("score")
        self._level = QLabel()
        self._level.setTextFormat(Qt.TextFormat.RichText)
        head.addWidget(self._score)
        head.addWidget(self._level, 1)
        self.body.addLayout(head)

        # Sade dilde yorumlar
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._text.setTextFormat(Qt.TextFormat.RichText)
        self.body.addWidget(self._text)

        # Ortalama / en yüksek tablosu
        self._table = QWidget()
        grid = QGridLayout(self._table)
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(6)
        for column, title in enumerate((tr("Donanım"), tr("Ortalama"), tr("En yüksek"), tr("Oyunun payı (ort.)"))):
            label = QLabel(title)
            label.setObjectName("tableHead")
            grid.addWidget(label, 0, column)
        self._cells: dict[tuple[str, int], QLabel] = {}
        self._row_widgets: dict[str, list[QLabel]] = {}
        for row, resource in enumerate(_TABLE_ROWS, start=1):
            # Grafikte çizgisi olan kaynakların yanında çizgi rengi gösterilir.
            color = style.SERIES.get(resource)
            swatch = ("<span style='color:{color}'>■</span> ").format(
                    color=color) if color else "&nbsp;&nbsp;&nbsp;&nbsp;"
            name = QLabel(swatch + tr(style.SERIES_LABELS[resource]))
            name.setTextFormat(Qt.TextFormat.RichText)
            grid.addWidget(name, row, 0)
            self._row_widgets[resource] = [name]
            for column in (1, 2, 3):
                cell = QLabel()
                self._cells[(resource, column)] = cell
                self._row_widgets[resource].append(cell)
                grid.addWidget(cell, row, column)
        grid.setColumnStretch(4, 1)
        self.body.addWidget(self._table)

        self._chart = LineChart()
        self.body.addWidget(self._chart, 100)
        # FPS ölçülebildiyse ayrı bir grafik (FPS yüzde değil, ekseni farklı)
        self._fps_chart = LineChart(unit="")
        self._fps_chart.setMinimumHeight(190)
        self._fps_chart.setVisible(False)
        self.body.addWidget(self._fps_chart, 80)
        # Grafik gizliyken (rapor yokken) boşluk alta gitsin, yazı üstte kalsın.
        self.body.addStretch(1)

    def show_session(self, db: Database, game: Game, session: Session | None) -> None:
        samples = db.list_samples(session.id) if session else []
        result = report.analyze(samples, game.name, memory_gb=_memory_gb())
        has_report = result is not None
        self._copy.setEnabled(has_report)
        self._table.setVisible(has_report)
        self._chart.setVisible(has_report)
        self._fps_chart.setVisible(bool(result and result.fps))
        self._score.setVisible(has_report)
        self._level.setVisible(has_report)

        if result is None:
            if session is None:
                text = tr("Bu oyun henüz oynanmadı. İlk oturumdan sonra rapor burada görünecek.")
            elif session.strain_score is not None:
                label, _level = report.score_level(session.strain_score)
                text = (tr('Bu oturumun zorlanma notu {strain_score} ({label}). Ayrıntılı ölçümleri '
                           "Ayarlar'dan temizlendiği için grafik gösterilemiyor.").format(
                                   strain_score=session.strain_score, label=label))
            else:
                text = tr("Bu oturum için performans kaydı yok.")
            self._text.setText(("<span style='color:{TEXT_MUTED}'>{text}</span>").format(
                    TEXT_MUTED=style.TEXT_MUTED, text=text))
            return

        color = style.STATUS[result.level]
        self._score.setText(f"{result.score}<span style='font-size:15px; color:{style.TEXT_MUTED}'> / 100</span>")
        self._level.setText(
            tr("<span style='color:{color}; font-size:16px'>●</span> <b "
               "style='font-size:16px'>{label}</b><br><span style='color:{TEXT_MUTED}'>Zorlanma notu: 0 "
               'rahat, 100 sürekli sınırda</span>').format(
                       color=color, label=result.label, TEXT_MUTED=style.TEXT_MUTED)
        )
        lines = list(result.lines)
        previous = [s.strain_score for s in db.list_sessions(game.id)
                    if s.started_at < session.started_at and s.strain_score is not None]
        comparison = report.compare_to_history(result.score, previous)
        if comparison:
            lines.append(comparison)
        self._text.setText("<br>".join(lines))
        self._report_text = report.as_text(
            result, game.name, session.started_at, stats.format_duration(session.duration_s),
            extra=[comparison] if comparison else None)

        for resource in report.OPTIONAL:
            for widget in self._row_widgets[resource]:
                widget.setVisible(resource in result.available)   # ölçülemeyen satır gizlenir
        for resource in _TABLE_ROWS:
            self._cells[(resource, 1)].setText(report.format_value(resource, result.average[resource]))
            self._cells[(resource, 2)].setText(report.format_value(resource, result.peak[resource]))
            share = result.game_average.get(resource)
            self._cells[(resource, 3)].setText("-" if share is None else percent(share))

        worst = result.worst
        self._chart.set_data(
            [s.ts for s in samples],
            [(tr(style.SERIES_LABELS[r]), style.SERIES[r], [report.value_of(s, r) for s in samples])
             for r in _CHART_LINES if r != "gpu" or result.has_gpu],
            marker=worst.ts if worst else None,
            marker_text=tr("En zor an"),
        )
        if result.fps:
            measured_fps = [s for s in samples if s.fps is not None]
            self._fps_chart.set_data(
                [s.ts for s in measured_fps],
                [(tr("FPS (ortalama)"), style.SERIES["fps"], [s.fps for s in measured_fps]),
                 (tr("%1 düşük FPS"), style.SERIES["fps_low"], [s.fps_low or 0.0 for s in measured_fps])],
                marker=result.fps.worst_ts,
                marker_text=tr("En sert düşüş"),
            )


    def _copy_report(self) -> None:
        if not self._report_text:
            return
        QApplication.clipboard().setText(self._report_text)
        self._copy.setText(tr("Kopyalandı"))
        # Bağlam nesnesi verilir: pencere 2 sn içinde kapanırsa zamanlayıcı iptal olur.
        QTimer.singleShot(2000, self._copy, lambda: self._copy.setText(tr("Raporu kopyala")))


def _memory_gb() -> int:
    """Bilgisayarın toplam belleği, GB (rapor önerileri için)."""
    try:
        return round(psutil.virtual_memory().total / 1024 ** 3)
    except Exception:
        return 0


class GameDialog(QDialog):
    playRequested = Signal(int)       # oyun kimliği
    folderRequested = Signal(int)
    optionsRequested = Signal(int)

    def __init__(self, db: Database, game: Game, session_id: int | None = None, parent=None):
        super().__init__(parent)
        self._db = db
        self._game = game
        self._sessions = db.list_sessions(game.id)
        self.setWindowTitle(game.name)
        self.resize(980, 860)   # ekrana sığmazsa rapor kaydırılır

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 18)
        layout.setSpacing(14)

        header = QHBoxLayout()
        self._title = QLabel(game.name)
        self._title.setObjectName("title")
        header.addWidget(self._title, 1)
        for text, signal, primary in ((tr("Klasörü aç"), self.folderRequested, False),
                                      (tr("Oyun ayarları…"), self.optionsRequested, False),
                                      ("▶  " + tr("Oyna"), self.playRequested, True)):
            button = QPushButton(text)
            if primary:
                button.setObjectName("primary")
            button.clicked.connect(lambda _checked=False, s=signal: s.emit(game.id))
            header.addWidget(button)
        layout.addLayout(header)

        # Oynanma özeti
        count = len(self._sessions)
        tracked = sum(s.duration_s for s in self._sessions)
        # Mağaza (Steam) daha fazla süre kaydettiyse o gösterilir: PwR Hub
        # kurulmadan önceki oynamalar da sayılsın.
        from_store = game.platform_seconds > tracked
        total = game.platform_seconds if from_store else tracked
        last = self._sessions[0].ended_at if count else None
        if game.platform_last_played:
            try:
                store_last = datetime.fromisoformat(game.platform_last_played)
                last = store_last if last is None or store_last > last else last
            except ValueError:
                pass
        tiles = [StatTile(tr("Toplam süre ({source} kaydı)").format(source=game.source_label)
                          if from_store else tr("Toplam süre")),
                 StatTile(tr("Son oynanma")),
                 StatTile(tr("Oturum sayısı")), StatTile(tr("Ortalama oturum"))]
        tiles[0].set_value(stats.format_duration(total))
        tiles[1].set_value(stats.format_date(last) if last else tr("Hiç"))
        tiles[2].set_value(str(count))
        tiles[3].set_value(stats.format_duration(tracked / count) if count else "-")
        layout.addWidget(tile_row(tiles))

        # İki sekme: genel bakış (grafikler) ve oturumlar (seçilen oturumun raporu)
        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_overview(), tr("Genel bakış"))
        sessions_tab = QWidget()
        body = QHBoxLayout(sessions_tab)
        body.setContentsMargins(0, 10, 0, 0)
        body.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(8)
        heading = QLabel(tr("Oturumlar"))
        heading.setObjectName("cardTitle")
        left.addWidget(heading)
        self._list = QListWidget()
        self._list.setFixedWidth(250)
        for session in self._sessions:
            self._list.addItem(QListWidgetItem(self._session_text(session)))
        self._list.currentRowChanged.connect(self._on_row_changed)
        left.addWidget(self._list, 1)
        body.addLayout(left)

        # Rapor uzun olabildiği için küçük ekranlarda kaydırılabilir.
        self._report = ReportPanel()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self._report)
        body.addWidget(scroll, 1)
        self._tabs.addTab(sessions_tab, tr("Oturumlar ({count})").format(count=count))
        layout.addWidget(self._tabs, 1)
        # Oyun bitince açıldıysa doğrudan o oturumun raporu; yoksa genel bakış.
        self._tabs.setCurrentIndex(1 if session_id is not None or not count else 0)

        # İstenen oturumu (yoksa en yenisini) seç
        row = next((i for i, s in enumerate(self._sessions) if s.id == session_id), 0)
        if self._sessions:
            self._list.setCurrentRow(row)
        else:
            self._report.show_session(db, game, None)

    def set_game_name(self, game_id: int, name: str) -> None:
        """Oyun yeniden adlandırıldıysa başlığı günceller (başka oyunsa yok sayar)."""
        if game_id == self._game.id:
            self._title.setText(name)
            self.setWindowTitle(name)

    def _build_overview(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(14)

        days = Card(tr("Son 30 gün"))
        self._days = BarChart()
        self._days.setMinimumHeight(200)
        self._days.set_bars(stats.daily_bars(self._sessions, 30, day_numbers=True))
        days.body.addWidget(self._days)
        layout.addWidget(days)

        scores = Card(tr("Zorlanma notu geçmişi"))
        hint = QLabel(tr('Son 30 oturum. Not yükseliyorsa bilgisayarın bu oyunda giderek zorlanıyor '
                         'demektir.'))
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        scores.body.addWidget(hint)
        self._scores = ScoreChart()
        scored = [(s.started_at, s.strain_score) for s in reversed(self._sessions)
                  if s.strain_score is not None]
        self._scores.set_points(scored[-30:])
        scores.body.addWidget(self._scores)
        layout.addWidget(scores)
        layout.addStretch(1)
        return page

    @staticmethod
    def _session_text(session: Session) -> str:
        when = stats.format_date(session.started_at)
        if ":" not in when:   # eski tarihlerde saat de görünsün
            when += f" {session.started_at:%H:%M}"
        line = f"{when}  ·  {stats.format_duration(session.duration_s)}"
        if session.strain_score is None:
            return tr('{line}\nPerformans kaydı yok').format(line=line)
        label, _level = report.score_level(session.strain_score)
        return tr("{line}\nZorlanma {score} · {label}").format(
                line=line, score=session.strain_score, label=label)

    def _on_row_changed(self, row: int) -> None:
        if 0 <= row < len(self._sessions):
            self._report.show_session(self._db, self._game, self._sessions[row])
