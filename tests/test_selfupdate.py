"""Tek tıkla güncelleme: sürüm bilgisi, indirme ve doğrulama, dosya değiştirme."""

import hashlib
import io

import pytest

from pwrhub import selfupdate

BASE = selfupdate.DOWNLOAD_PREFIX + "v9.0.0/"


def release_json(digest=True):
    body = b"yeni kurulum"
    return {
        "tag_name": "v9.0.0",
        "assets": [
            {"name": "PwRHub-Kurulum-9.0.0.exe", "browser_download_url": BASE + "PwRHub-Kurulum-9.0.0.exe",
             "size": len(body), "digest": "sha256:" + hashlib.sha256(body).hexdigest() if digest else None},
            {"name": "PwRHub.exe", "browser_download_url": BASE + "PwRHub.exe", "size": 5},
            {"name": "PwRHub.exe", "browser_download_url": "https://kotu.example/PwRHub.exe", "size": 5},
        ],
    }


def test_parse_release_keeps_only_project_downloads():
    release = selfupdate.parse_release(release_json())
    assert release.tag == "v9.0.0"
    assert release.installer.name == "PwRHub-Kurulum-9.0.0.exe" and len(release.installer.sha256) == 64
    assert release.portable.url == BASE + "PwRHub.exe"          # başka siteden gelen dosya yok sayıldı
    assert selfupdate.parse_release({"assets": []}) is None
    assert selfupdate.parse_release("bozuk") is None
    assert selfupdate.asset_for(release, selfupdate.INSTALLED) is release.installer
    assert selfupdate.asset_for(release, selfupdate.PORTABLE) is release.portable
    assert selfupdate.asset_for(release, "") is None


def test_install_kind(tmp_path):
    exe = tmp_path / "PwR Hub" / "PwRHub.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"x")
    assert selfupdate.install_kind(str(exe)) == selfupdate.PORTABLE
    (exe.parent / "unins000.exe").write_bytes(b"x")
    assert selfupdate.install_kind(str(exe)) == selfupdate.INSTALLED
    assert selfupdate.install_kind() == ""      # testler kaynak koddan çalışır: kendini güncellemez


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_download(monkeypatch, body: bytes):
    monkeypatch.setattr(selfupdate.urllib.request, "urlopen", lambda request, timeout: FakeResponse(body))


def test_download_verifies_size_and_checksum(tmp_path, monkeypatch):
    asset = selfupdate.parse_release(release_json()).installer
    fake_download(monkeypatch, b"yeni kurulum")
    seen = []
    path = selfupdate.download(asset, tmp_path, seen.append)
    assert path.read_bytes() == b"yeni kurulum" and seen[-1] == 100

    fake_download(monkeypatch, b"yeni kurulu")                       # eksik
    with pytest.raises(selfupdate.UpdateError, match="eksik"):
        selfupdate.download(asset, tmp_path / "b")
    fake_download(monkeypatch, b"YENI KURULUM")                      # aynı boy, farklı içerik
    with pytest.raises(selfupdate.UpdateError, match="doğrulanamadı"):
        selfupdate.download(asset, tmp_path / "c")
    assert not list((tmp_path / "c").iterdir())                       # yarım dosya kalmaz

    def offline(request, timeout):
        raise OSError("ağ yok")
    monkeypatch.setattr(selfupdate.urllib.request, "urlopen", offline)
    with pytest.raises(selfupdate.UpdateError, match="ağ yok"):
        selfupdate.download(asset, tmp_path / "d")

    fake_download(monkeypatch, b"yeni kurulum")
    with pytest.raises(selfupdate.UpdateCancelled):
        selfupdate.download(asset, tmp_path / "e", cancelled=lambda: True)
    bad = selfupdate.Asset("x.exe", "https://kotu.example/x.exe", 1)
    with pytest.raises(selfupdate.UpdateError):
        selfupdate.download(bad, tmp_path / "f")


def test_replace_portable_and_cleanup(tmp_path):
    current = tmp_path / "PwRHub.exe"
    current.write_bytes(b"eski")
    new = tmp_path / "indirilen" / "PwRHub.exe"
    new.parent.mkdir()
    new.write_bytes(b"yeni")
    selfupdate.replace_portable(new, current)
    assert current.read_bytes() == b"yeni" and (tmp_path / "PwRHub.exe.old").read_bytes() == b"eski"
    selfupdate.cleanup_old(str(current))
    assert not (tmp_path / "PwRHub.exe.old").exists() and current.exists()


def test_replace_portable_restores_old_file_on_failure(tmp_path):
    current = tmp_path / "PwRHub.exe"
    current.write_bytes(b"eski")
    with pytest.raises(selfupdate.UpdateError):
        selfupdate.replace_portable(tmp_path / "olmayan.exe", current)
    assert current.read_bytes() == b"eski"


def test_installer_is_started_directly_without_powershell(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    installer = tmp_path / "PwRHub-Kurulum-9.0.0.exe"
    selfupdate.apply(installer, selfupdate.INSTALLED)
    args, options = calls[0]
    assert args == [str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/PWRHUBUPDATE=1"]
    assert "powershell" not in " ".join(args).lower() and options["close_fds"]
    with pytest.raises(selfupdate.UpdateError):
        selfupdate.apply(tmp_path / "x", "")

    def broken(args, **kw):
        raise OSError("engellendi")
    monkeypatch.setattr(selfupdate.subprocess, "Popen", broken)
    with pytest.raises(selfupdate.UpdateError, match="engellendi"):
        selfupdate.apply(installer, selfupdate.INSTALLED)


def test_portable_restart_waits_for_old_process(monkeypatch, tmp_path):
    current = tmp_path / "PwRHub.exe"
    current.write_bytes(b"eski")
    new = tmp_path / "indir" / "PwRHub.exe"
    new.parent.mkdir()
    new.write_bytes(b"yeni")
    calls = []
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda args, **kw: calls.append(args))
    monkeypatch.setattr(selfupdate.sys, "executable", str(current))
    selfupdate.apply(new, selfupdate.PORTABLE)
    assert current.read_bytes() == b"yeni"
    assert calls == [[str(current), "--after-update", str(selfupdate.os.getpid())]]


def test_finish_portable_copies_itself_into_place(monkeypatch, tmp_path):
    new = tmp_path / "indir" / "PwRHub.exe"
    new.parent.mkdir()
    new.write_bytes(b"yeni")
    target = tmp_path / "PwRHub.exe"
    target.write_bytes(b"eski")
    calls = []
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda args, **kw: calls.append(args))
    monkeypatch.setattr(selfupdate.sys, "executable", str(new))
    assert selfupdate.finish_portable(target, attempts=1)
    assert target.read_bytes() == b"yeni" and calls == [[str(target)]]
    assert not selfupdate.finish_portable(tmp_path / "olmayan" / "PwRHub.exe", attempts=2, delay=0)
    selfupdate.wait_for_exit(999999, timeout=0.1)        # olmayan süreç: beklemeden döner


def test_rename_is_retried_and_falls_back_to_swap_after_exit(tmp_path, monkeypatch):
    current = tmp_path / "PwRHub.exe"
    current.write_bytes(b"eski")
    new = tmp_path / "indir" / "PwRHub.exe"
    new.parent.mkdir()
    new.write_bytes(b"yeni")
    real_rename = type(current).rename
    failures = {"left": 2}

    def flaky(self, target):
        if self.name == "PwRHub.exe" and failures["left"]:
            failures["left"] -= 1
            raise PermissionError(32, "kullanımda")
        return real_rename(self, target)

    monkeypatch.setattr(type(current), "rename", flaky)
    selfupdate.replace_portable(new, current, attempts=5, delay=0)       # iki kez kilitli, üçüncüde olur
    assert current.read_bytes() == b"yeni"

    # Hiç değiştirilemezse: PwR Hub kapanınca değiştirilip açılır.
    current.write_bytes(b"eski")
    new.write_bytes(b"yeni")
    failures["left"] = 99
    calls = []
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda args, **kw: calls.append(args))
    monkeypatch.setattr(selfupdate.sys, "executable", str(current))
    monkeypatch.setattr(selfupdate.time, "sleep", lambda s: None)
    selfupdate.apply(new, selfupdate.PORTABLE)
    # Yeni dosya geçici klasörden açılır; PwR Hub kapanınca kendini yerine koyar.
    assert calls == [[str(new), "--finish-update", str(current), "--after-update", str(selfupdate.os.getpid())]]
    assert current.read_bytes() == b"eski"                               # şimdilik dokunulmadı


def test_new_process_does_not_inherit_old_bundle_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "C:\\Temp\\_MEI123")
    monkeypatch.setenv("_MEIPASS2", "C:\\Temp\\_MEI123")
    monkeypatch.setenv("PWRHUB_DATA_DIR", "C:\\veri")
    calls = []
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda args, **kw: calls.append(kw["env"]))
    selfupdate.apply(tmp_path / "PwRHub-Kurulum-9.0.0.exe", selfupdate.INSTALLED)
    env = calls[0]
    assert "_PYI_APPLICATION_HOME_DIR" not in env and "_MEIPASS2" not in env
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1" and env["PWRHUB_DATA_DIR"] == "C:\\veri"
