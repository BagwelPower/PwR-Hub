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
        sysinfo.DISPLAY_KEY + "\\0001": {"driverdesc": "Microsoft Hyper-V Video"},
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


# ------------------------------------------------------------------ işlemci sıcaklığı

def test_zone_celsius_prefers_precise_counter_and_filters_nonsense():
    from pwrhub.thermal import zone_celsius

    precise = [("\\\\_TZ.CPUZ", 3431.0), ("\\\\_TZ.TZ01", 3011.0)]      # 70,0 °C ve 27,9 °C
    assert zone_celsius(precise, [("x", 400.0)]) == 70.0
    assert zone_celsius([], [("x", 345.0), ("y", 600.0)]) == 71.9         # 600 K anlamsız
    assert zone_celsius([], [("x", 0.0)]) is None


def test_stuck_temperature_is_treated_as_fake():
    from pwrhub import thermal

    readings = iter([[("z", 3010.0)]] * (thermal.STUCK_READS + 5))
    reader = thermal.CpuTempReader(source=lambda: (next(readings), []))
    values = [reader.read() for _ in range(thermal.STUCK_READS + 3)]
    assert values[0] == 27.9 and values[-1] is None and not reader.available


def test_steady_real_temperature_is_not_fake():
    from pwrhub import thermal

    reader = thermal.CpuTempReader(source=lambda: ([], [("z", 343.0)]))   # sabit 69,9 °C
    assert all(reader.read() == 69.9 for _ in range(thermal.STUCK_READS * 2)) and reader.available


def test_changing_temperature_keeps_reading():
    from pwrhub import thermal

    counter = iter(range(1000))
    reader = thermal.CpuTempReader(source=lambda: ([("z", 3300.0 + next(counter) % 7)], []))
    assert all(reader.read() is not None for _ in range(thermal.STUCK_READS * 2))


def test_cpu_temperature_in_report():
    t0 = datetime(2026, 11, 20, 21, 0)
    samples = [Sample(t0 + timedelta(seconds=3 * i), 60, 50, 5, cpu_temp=70 + (i > 50) * 27) for i in range(100)]
    result = report.analyze(samples, "Hades")
    assert "ctemp" in result.available and result.worst.resource == "ctemp"
    assert "işlemci 97°C sıcaklığa ulaştı" in result.lines[0]
    assert any("işlemci 90°C'nin üzerindeydi" in line for line in result.lines)
    assert any("termal macun" in line for line in result.lines)
    assert report.format_value("ctemp", 97) == "97°C"
    text = report.as_text(result, "Hades", t0, "5 dk")
    assert "İşlemci sıcaklığı: 84°C / 97°C" in text or "İşlemci sıcaklığı:" in text
    assert "ctemp" not in report.analyze([Sample(t0, 10, 10, 1)], "Hades").available


def test_cpu_temperature_is_stored(tmp_path):
    db = Database(tmp_path / "t.db")
    db.add_sample(1, Sample(datetime(2026, 11, 20), 10, 20, 5, cpu_temp=66.5))
    assert db.list_samples(1)[0].cpu_temp == 66.5
    db.close()


def test_fake_temperature_comes_back_when_it_changes():
    from pwrhub import thermal

    values = [3010.0] * (thermal.STUCK_READS + 5) + [3300.0]
    feed = iter(values)
    reader = thermal.CpuTempReader(source=lambda: ([("z", next(feed))], []))
    results = [reader.read() for _ in values]
    assert results[thermal.STUCK_READS + 2] is None and not any(results[thermal.STUCK_READS + 1:-1])
    assert results[-1] == thermal.zone_celsius([("z", 3300.0)], []) and reader.available
