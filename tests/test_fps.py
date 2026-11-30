"""FPS ölçümü: PresentMon çıktısının okunması, özet, izleme ve rapor."""

from datetime import datetime, timedelta

from pwrhub import fps, report
from pwrhub.db import Database
from pwrhub.models import SOURCE_STEAM, Game, Sample
from pwrhub.monitor import MonitorEngine
from pwrhub.procscan import ProcInfo
from tests.test_perf import GB, FakeScanner, FakeSystem

T0 = datetime(2026, 11, 30, 21, 0)


def test_summarize_reports_average_low_and_spikes():
    frames = [10.0] * 196 + [40.0, 45.0, 12.0, 11.0]   # ~100 FPS, iki uzun kare
    stats = fps.summarize(frames)
    assert round(stats.fps) == 97 and stats.frames == 200
    assert round(stats.fps_low) == round(1000 / 40)
    assert stats.spikes == 2
    assert fps.summarize([16.0] * 3) is None             # çok az kare
    assert fps.summarize([0.0, -1, 9999] * 5) is None    # anlamsız değerler elenir


def test_is_spike_needs_both_ratio_and_absolute_gap():
    assert fps.is_spike(40, 16)
    assert not fps.is_spike(7, 3)        # 2 katından uzun ama yalnızca 4 ms fark: hissedilmez
    assert not fps.is_spike(25, 16)


def test_parse_presentmon_csv_with_either_column_name():
    for column in ("MsBetweenPresents", "FrameTime"):
        collector = fps.FrameCollector()
        lines = [f"Application,ProcessID,SwapChainAddress,{column},Other\n",
                 "game.exe,100,0x1,16.6,x\n", "dwm.exe,5,0x2,16.6,x\n",
                 "game.exe,100,0x1,bozuk,x\n", "kısa satır\n"] + ["game.exe,100,0x1,16.6,x\n"] * 9
        fps.parse_lines(lines, collector)
        stats = collector.take({100})
        assert stats is not None and stats.frames == 10 and round(stats.fps) == 60
        assert collector.take({100}) is None             # alınan kareler bir daha sayılmaz


def test_collector_uses_the_process_drawing_most_frames():
    collector = fps.FrameCollector()
    for _ in range(50):
        collector.add(1, 8.0)       # oyun 125 FPS
    for _ in range(10):
        collector.add(2, 33.0)      # oyunun başlatıcı penceresi
    assert round(collector.take({1, 2}).fps) == 125


def test_parse_without_frame_column_stops():
    collector = fps.FrameCollector()
    fps.parse_lines(["Application,ProcessID\n", "a,1\n"], collector)
    assert collector.take({1}) is None


class FakeFps:
    def __init__(self):
        self.collector = fps.FrameCollector()
        self.started = self.stopped = 0
        self.running = False

    def start(self):
        if not self.running:
            self.started += 1
        self.running = True

    def stop(self):
        if self.running:
            self.stopped += 1
        self.running = False
        self.collector.clear()

    def take(self, pids):
        return self.collector.take(pids)


def test_engine_runs_fps_only_while_a_game_is_open(tmp_path):
    db = Database(tmp_path / "f.db")
    db.sync_source(SOURCE_STEAM, [Game(source=SOURCE_STEAM, source_id="1", name="Hades",
                                       install_dir="/lib/Hades")])
    scanner, frames = FakeScanner(), FakeFps()
    engine = MonitorEngine(db, scanner, FakeSystem(), fps=frames)
    game = ProcInfo(10, "Hades.exe", "/lib/Hades/Hades.exe", cpu=30, rss=4 * GB)

    engine.tick(T0)
    assert frames.started == 0                          # oyun yokken PresentMon çalışmaz
    scanner.procs = [game]
    for step in range(1, 30):
        for _ in range(180):
            frames.collector.add(10, 16.0)               # oyun 60 FPS
        frames.collector.add(999, 5.0)                   # başka bir program
        engine.tick(T0 + timedelta(seconds=step * 3))
    assert frames.started == 1 and frames.running
    scanner.procs = []
    engine.tick(T0 + timedelta(seconds=200))
    assert frames.stopped == 1 and not frames.running

    session = db.list_sessions()[0]
    samples = db.list_samples(session.id)
    assert samples and all(round(s.fps) == 62 for s in samples)   # 16 ms = 62,5 FPS
    result = report.analyze(samples, "Hades")
    assert result.fps is not None and round(result.fps.average) == 62
    assert "Oyun ortalama 62 FPS" in result.lines[0]
    db.close()


def test_fps_measurement_can_be_turned_off(tmp_path):
    db = Database(tmp_path / "k.db")
    db.set_flag(fps.KEY_ENABLED, False)
    db.sync_source(SOURCE_STEAM, [Game(source=SOURCE_STEAM, source_id="1", name="H", install_dir="/lib/H")])
    scanner, frames = FakeScanner(), FakeFps()
    engine = MonitorEngine(db, scanner, FakeSystem(), fps=frames)
    scanner.procs = [ProcInfo(10, "H.exe", "/lib/H/H.exe")]
    for step in range(5):
        engine.tick(T0 + timedelta(seconds=step * 3))
    assert frames.started == 0
    db.close()


def _sample(minute, fps_value, low, spikes=0, cpu=30.0):
    return Sample(ts=T0 + timedelta(minutes=minute), cpu=cpu, mem=40, disk=5, game_cpu=cpu - 5, game_mem=20,
                  game_disk=0, fps=fps_value, fps_low=low, frame_spikes=spikes)


def test_report_explains_fps_drop_with_strained_resource():
    samples = [_sample(i, 120, 95) for i in range(20)]
    samples[7] = _sample(7, 70, 20, spikes=6, cpu=99)    # işlemci tıkanınca sert düşüş
    result = report.analyze(samples, "Oyun")
    assert result.fps.spikes == 6 and result.fps.worst_ts == samples[7].ts
    text = " ".join(result.lines)
    assert "6 kez gözle görülebilecek takılma" in text
    assert "21:07 civarındaydı (20 FPS); o sırada işlemci zorlanıyordu" in text
    assert "FPS: ortalama 118" in report.as_text(result, "Oyun", T0, "20 dk")


def test_report_blames_the_game_when_resources_were_fine():
    samples = [_sample(i, 120, 95) for i in range(20)]
    samples[3] = _sample(3, 110, 30, spikes=2)
    text = " ".join(report.analyze(samples, "Oyun").lines)
    assert "kaynakları rahattı" in text


def test_report_without_fps_has_no_fps_lines():
    samples = [_sample(i, None, None) for i in range(5)]
    result = report.analyze(samples, "Oyun")
    assert result.fps is None and not any("FPS" in line for line in result.lines)


def test_reader_without_tool_is_unavailable(tmp_path):
    reader = fps.FpsReader(exe=None)
    reader._exe = None
    assert not reader.available
    reader.start()
    assert not reader.running and reader.take({1}) is None
    reader.stop()


def test_nice_axis_ceiling():
    from pwrhub.ui.charts import nice_ceiling

    assert nice_ceiling(0) == 30 and nice_ceiling(61) == 90 and nice_ceiling(143) == 150
    assert nice_ceiling(700) == 800
