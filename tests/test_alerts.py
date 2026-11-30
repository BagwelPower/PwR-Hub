"""Oyun sırasında anlık uyarılar."""

from datetime import datetime, timedelta

from pwrhub import alerts
from pwrhub.db import Database
from pwrhub.models import SOURCE_STEAM, Game, Sample
from pwrhub.monitor import MonitorEngine
from pwrhub.procscan import ProcInfo, SystemUsage
from tests.test_perf import GB, FakeScanner, FakeSystem

T0 = datetime(2026, 11, 30, 21, 0)


def sample(seconds, **values):
    base = dict(cpu=40, mem=60, disk=5, game_cpu=30, game_mem=30, game_disk=0)
    base.update(values)
    return Sample(ts=T0 + timedelta(seconds=seconds), **base)


def test_alert_needs_sustained_condition_and_has_cooldown():
    tracker = alerts.AlertTracker()
    assert tracker.update(1, sample(0, gpu_temp=93)) == []
    assert tracker.update(1, sample(9, gpu_temp=94)) == []
    assert tracker.update(1, sample(12, gpu_temp=70)) == []          # düştü: süre sıfırlanır
    assert tracker.update(1, sample(15, gpu_temp=92)) == []
    assert tracker.update(1, sample(30, gpu_temp=89)) == []          # sınırın biraz altı: süre sürer ama uyarmaz
    [alert] = tracker.update(1, sample(36, gpu_temp=91))
    assert alert.kind == "gpu_temp" and alert.title == "Ekran kartı çok ısındı: 91°C"
    assert tracker.update(1, sample(60, gpu_temp=95)) == []          # 10 dakika içinde yinelenmez
    assert len(tracker.update(1, sample(36 + 601, gpu_temp=95))) == 1
    assert tracker.update(1, sample(700, gpu_temp=None)) == []       # ölçülemeyen değer uyarmaz


def test_memory_alert_names_the_culprit():
    tracker = alerts.AlertTracker()
    tracker.update(2, sample(0, mem=97, top_mem_name="chrome.exe", top_mem=45, game_mem=30))
    [alert] = tracker.update(2, sample(21, mem=97, top_mem_name="chrome.exe", top_mem=45, game_mem=30))
    assert alert.title == "Bellek neredeyse dolu: %97"
    assert "Chrome (tarayıcı) belleğin %45 kadarını kullanıyor" in alert.text
    tracker.forget(2)
    assert tracker.update(2, sample(22, mem=97)) == []                # yeni oturum gibi baştan sayar


def test_engine_raises_alerts_while_playing(tmp_path):
    db = Database(tmp_path / "a.db")
    db.sync_source(SOURCE_STEAM, [Game(source=SOURCE_STEAM, source_id="1", name="Hades", install_dir="/lib/Hades")])
    scanner, system = FakeScanner(), FakeSystem()
    engine = MonitorEngine(db, scanner, system)
    scanner.procs = [ProcInfo(10, "Hades.exe", "/lib/Hades/Hades.exe", cpu=30, rss=4 * GB)]
    system.usage = SystemUsage(cpu=50, mem=60, disk=5, mem_total=16 * GB, gpu_temp=93.0)
    raised = []
    for step in range(15):
        raised += [e for e in engine.tick(T0 + timedelta(seconds=step * 3)) if e.kind == "alert"]
    assert len(raised) == 1 and "93°C" in raised[0].title and raised[0].session_id is not None

    db.set_flag(alerts.KEY_ENABLED, False)                            # kapatıldı: bir sonraki oyunda uyarmaz
    scanner.procs = []
    engine.tick(T0 + timedelta(seconds=200))
    scanner.procs = [ProcInfo(11, "Hades.exe", "/lib/Hades/Hades.exe", cpu=30, rss=4 * GB)]
    later = []
    for step in range(15):
        later += [e for e in engine.tick(T0 + timedelta(seconds=300 + step * 3)) if e.kind == "alert"]
    assert later == []
    db.close()
