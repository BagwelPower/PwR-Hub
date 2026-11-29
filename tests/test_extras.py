"""1.0: sistem bilgisi, rapor karşılaştırma/metin, mola hatırlatıcısı."""

from datetime import datetime, timedelta

import pytest

from pwrhub import registry, reminder, report, sysinfo
from pwrhub.db import Database
from pwrhub.models import Sample

GB = 1024 ** 3


# ------------------------------------------------------------------ sistem bilgisi

def test_collect_never_fails_and_reads_this_machine():
    info = sysinfo.collect()
    assert info.memory > 0 and info.threads >= 1
    assert isinstance(info.disks, list) and isinstance(info.gpus, list)


def test_windows_values_from_registry(monkeypatch):
    tree = {
        sysinfo.CPU_KEY: {"processornamestring": "  AMD Ryzen 7   5800X 8-Core Processor  "},
        sysinfo.DISPLAY_KEY + "\\0000": {"driverdesc": "NVIDIA GeForce RTX 3060",
                                         "hardwareinformation.qwmemorysize": 12 * GB},
        sysinfo.DISPLAY_KEY + "\\0001": {"driverdesc": "Microsoft Basic Display Adapter"},
        sysinfo.DISPLAY_KEY + "\\0002": {"driverdesc": "AMD Radeon(TM) Graphics",
                                         "hardwareinformation.memorysize": (512 * 1024 ** 2).to_bytes(8, "little")},
        sysinfo.WINVER_KEY: {"productname": "Windows 10 Pro", "currentbuild": "22631", "displayversion": "23H2"},
    }
    monkeypatch.setattr(registry, "values", lambda hive, path: tree.get(path, {}))
    monkeypatch.setattr(registry, "subkeys", lambda hive, path: ["0000", "0001", "0002", "Configuration"]
                        if path == sysinfo.DISPLAY_KEY else [])
    monkeypatch.setattr(sysinfo.sys, "platform", "win32")
    assert sysinfo._cpu_name() == "AMD Ryzen 7 5800X 8-Core Processor"
    gpus = sysinfo._gpus()
    assert [(g.name, g.memory) for g in gpus] == [("NVIDIA GeForce RTX 3060", 12 * GB),
                                                   ("AMD Radeon(TM) Graphics", 512 * 1024 ** 2)]
    assert sysinfo._os_name() == "Windows 11 Pro 23H2"           # yapı numarasından Windows 11


def test_low_disk_rule():
    assert sysinfo.Disk("C:\\", 500 * GB, 10 * GB).low                  # %2, 10 GB
    assert not sysinfo.Disk("D:\\", 4000 * GB, 300 * GB).low             # %7,5 ama 300 GB boş
    assert not sysinfo.Disk("E:\\", 100 * GB, 40 * GB).low
    info = sysinfo.SystemInfo(memory=int(15.8 * GB), disks=[sysinfo.Disk("C:\\", 500 * GB, 10 * GB)])
    assert info.memory_gb == 16 and [d.mount for d in info.low_disks] == ["C:\\"]
    assert sysinfo.format_bytes(512 * GB) == "512 GB" and sysinfo.format_bytes(2 * 1024 * GB) == "2.0 TB"


# ------------------------------------------------------------------ rapor

def mem_session(n=50):
    t0 = datetime(2026, 11, 20, 21, 0)
    return [Sample(t0 + timedelta(seconds=3 * i), 30, 96, 5, game_mem=60, top_mem_name="chrome.exe", top_mem=20)
            for i in range(n)]


def test_memory_advice_only_for_small_ram():
    lines = report.analyze(mem_session(), "Hades", memory_gb=8).lines
    assert any("8 GB bellek var" in line for line in lines)
    assert not any("GB bellek var" in line for line in report.analyze(mem_session(), "Hades", memory_gb=32).lines)
    assert not any("GB bellek var" in line for line in report.analyze(mem_session(), "Hades").lines)


@pytest.mark.parametrize("score, previous, expected", [
    (40, [10, 20], None),                                     # yeterli geçmiş yok
    (60, [20, 25, 30, 25], "belirgin şekilde daha zorlu"),
    (10, [40, 45, 50], "belirgin şekilde daha rahat"),
    (30, [25, 30, 35], "ortalamana (30) yakın"),
])
def test_compare_to_history(score, previous, expected):
    text = report.compare_to_history(score, previous)
    assert (text is None) if expected is None else (expected in text)


def test_report_as_text():
    result = report.analyze(mem_session(), "Hades", memory_gb=16)
    text = report.as_text(result, "Hades", datetime(2026, 11, 20, 21, 0), "2 sa 30 dk", extra=["Ek satır."])
    lines = text.splitlines()
    assert lines[0] == "PwR Hub performans raporu: Hades"
    assert lines[1] == "20.11.2026 21:00 · 2 sa 30 dk"
    assert lines[2].startswith("Zorlanma notu: ") and "/100" in lines[2]
    assert "- Ek satır." in lines and "Bellek: %96 / %96" in lines
    assert not any(line.startswith("Ekran kartı") for line in lines)    # ölçülmeyen kaynak yazılmaz


# ------------------------------------------------------------------ mola hatırlatıcısı

@pytest.mark.parametrize("elapsed, every, last, expected", [
    (30, 60, 0, None), (61, 60, 0, 60), (90, 60, 60, None), (125, 60, 60, 120),
    (400, 60, 60, 360), (500, 0, 0, None),
    (130, 120, 120, None), (240, 120, 120, 240),     # aralık 60'tan 120'ye çıkarıldı
    (125, 60, 120, None), (180, 60, 120, 180),       # aralık 120'den 60'a indirildi
])
def test_break_due(elapsed, every, last, expected):
    assert reminder.due(elapsed, every, last) == expected


def test_break_message_and_setting(tmp_path):
    title, text = reminder.message("Hades", 150)
    assert title == "Mola zamanı" and text.startswith("2 saat 30 dakika süredir Hades oynuyorsun.")
    assert reminder.long_duration(60) == "1 saat" and reminder.long_duration(45) == "45 dakika"
    db = Database(tmp_path / "r.db")
    assert reminder.interval(db) == 0
    db.set_setting(reminder.KEY, "120")
    assert reminder.interval(db) == 120
    db.set_setting(reminder.KEY, "bozuk")
    assert reminder.interval(db) == 0
    db.close()
