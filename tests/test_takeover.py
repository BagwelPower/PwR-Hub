"""Eski sürüm açıkken yeni sürüm açılınca eskisinin kapatılması."""

from pwrhub import takeover


class FakeProc:
    def __init__(self, pid, name, exe):
        self.pid = pid
        self.info = {"pid": pid, "name": name, "exe": exe}
        self.terminated = False

    def terminate(self):
        self.terminated = True


def test_only_older_pwrhub_processes_are_closed(monkeypatch):
    procs = [
        FakeProc(10, "PwRHub.exe", "C:\\Eski\\PwRHub.exe"),          # 1.1.0
        FakeProc(11, "PwRHub.exe", "C:\\Yeni\\PwRHub.exe"),          # 1.2.2 (aynı sürüm)
        FakeProc(12, "PwRHub.exe", "C:\\Cok eski\\PwRHub.exe"),      # sürümü okunamıyor
        FakeProc(13, "chrome.exe", "C:\\Chrome\\chrome.exe"),
        FakeProc(14, "PwRHub.exe", "C:\\Bu\\PwRHub.exe"),            # bu sürecin kendisi
    ]
    versions = {"C:\\Eski\\PwRHub.exe": (1, 1, 0, 0), "C:\\Yeni\\PwRHub.exe": (1, 2, 2, 0)}
    monkeypatch.setattr("psutil.process_iter", lambda attrs: procs)
    monkeypatch.setattr("psutil.wait_procs", lambda procs, timeout: (procs, []))
    monkeypatch.setattr(takeover, "_ours", lambda: {14})
    version_of = lambda path: versions.get(path, ())   # noqa: E731
    assert [p.pid for p in takeover.older_instances("1.2.2", version_of)] == [10, 12]
    assert takeover.close_older("1.2.2", version_of) == 2
    assert [p.pid for p in procs if p.terminated] == [10, 12]


def test_parse_and_file_version():
    assert takeover.parse("1.2.2") == (1, 2, 2, 0) and takeover.parse("v10.0") == (10, 0, 0, 0)
    assert takeover.parse("1.2.2") > (1, 1, 0, 0)
    assert takeover.file_version("olmayan.exe") == ()      # Windows dışında ya da okunamazsa boş
