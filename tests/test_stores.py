"""GOG ve Ubisoft tarayıcıları, komut satırı ayrıştırma, başlatma ayarları."""

import sys

import pytest

from pwrhub import launcher, registry
from pwrhub.cmdline import build_args, split_command
from pwrhub.db import Database
from pwrhub.library import refresh_library
from pwrhub.models import SOURCE_GOG, SOURCE_MANUAL, SOURCE_UBISOFT, Game
from pwrhub.scanners.gog import scan_gog
from pwrhub.scanners.ubisoft import scan_ubisoft
from tests.conftest import make_exe

GOG = r"SOFTWARE\WOW6432Node\GOG.com\Games"
UBI = r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs"
UNINSTALL = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"   # 32 bit kayıt


@pytest.fixture(autouse=True)
def installed_dirs(monkeypatch):
    """Kayıttaki klasörler bu testlerde "diskte var" sayılır."""
    monkeypatch.setattr("pwrhub.scanners.ubisoft._exists", lambda path: True)
    monkeypatch.setattr("pwrhub.scanners.gog._exists", lambda path: True)


@pytest.fixture
def fake_registry(monkeypatch):
    """Sahte kayıt defteri: {yol: {değer adı: değer}}; alt anahtarlar yoldan çıkarılır."""
    tree: dict[str, dict] = {}

    def subkeys(hive, path):
        prefix = path + "\\"
        return sorted({k[len(prefix):].split("\\")[0] for k in tree if k.startswith(prefix)})

    def values(hive, path):
        return {k.lower(): v for k, v in tree.get(path, {}).items()}

    monkeypatch.setattr(registry, "subkeys", subkeys)
    monkeypatch.setattr(registry, "values", values)
    return tree


@pytest.mark.parametrize("command, expected", [
    ('"C:\\GOG Games\\Oyun\\oyun.exe"', ("C:\\GOG Games\\Oyun\\oyun.exe", "")),
    ('"C:\\GOG Games\\X\\DOSBOX\\DOSBox.exe" -conf "..\\x.conf" -noconsole',
     ("C:\\GOG Games\\X\\DOSBOX\\DOSBox.exe", '-conf "..\\x.conf" -noconsole')),
    ("C:\\Oyunlar\\Uzun Ad\\oyun.exe -windowed", ("C:\\Oyunlar\\Uzun Ad\\oyun.exe", "-windowed")),
    ("", ("", "")),
    ("C:\\GOG Games\\Some Game\\start.bat", ("C:\\GOG Games\\Some Game\\start.bat", "")),
    ("C:\\GOG Games\\X\\run.cmd /q", ("C:\\GOG Games\\X\\run.cmd", "/q")),
    ('"C:\\yarım tırnak\\oyun.exe', ("C:\\yarım tırnak\\oyun.exe", "")),
])
def test_split_command(command, expected):
    assert split_command(command) == expected


def test_build_args():
    assert build_args("C:\\a\\o.exe", "") == ["C:\\a\\o.exe"]
    if sys.platform == "win32":
        assert build_args("C:\\a b\\o.exe", '-x "y z"') == '"C:\\a b\\o.exe" -x "y z"'
    else:
        assert build_args("/a/o", '-x "y z"') == ["/a/o", "-x", "y z"]


def test_scan_gog_reads_games_and_skips_dlc(fake_registry):
    fake_registry[f"{GOG}\\1207658924"] = {
        "gameName": "Kristal Geçit", "path": "C:\\GOG Games\\Kristal",
        "exe": "C:\\GOG Games\\Kristal\\kristal.exe",
        "launchCommand": '"C:\\GOG Games\\Kristal\\kristal.exe" -skipintro',
    }
    fake_registry[f"{GOG}\\1207658925"] = {
        "gameName": "Eski Kale", "path": "C:\\GOG Games\\Kale", "launchCommand": "",
        "exe": "C:\\GOG Games\\Kale\\DOSBOX\\DOSBox.exe", "launchParam": "-conf kale.conf",
    }
    fake_registry[f"{GOG}\\1500000000"] = {   # DLC
        "gameName": "Kristal Geçit: Ek Paket", "path": "C:\\GOG Games\\Kristal",
        "exe": "C:\\GOG Games\\Kristal\\kristal.exe", "dependsOn": "1207658924",
    }
    fake_registry[f"{GOG}\\bozuk"] = {"gameName": "Yolu yok"}
    games = {g.name: g for g in scan_gog()}
    assert set(games) == {"Kristal Geçit", "Eski Kale"}
    assert games["Kristal Geçit"].launch_args == "-skipintro"
    assert games["Kristal Geçit"].exe_path.endswith("kristal.exe") and not games["Kristal Geçit"].launch_uri
    assert games["Eski Kale"].launch_args == "-conf kale.conf"
    assert games["Eski Kale"].launches_exe


def test_scan_ubisoft_uses_uninstall_name_and_launcher_uri(fake_registry):
    fake_registry[f"{UBI}\\635"] = {"InstallDir": "D:/Ubisoft Games/Mavi Ufuk/"}
    fake_registry[f"{UNINSTALL}\\Uplay Install 635"] = {"DisplayName": "Mavi Ufuk"}
    fake_registry[f"{UBI}\\720"] = {"InstallDir": "D:/Ubisoft Games/Adsız Oyun"}
    fake_registry[f"{UBI}\\999"] = {"InstallDir": ""}
    games = {g.source_id: g for g in scan_ubisoft()}
    assert set(games) == {"635", "720"}
    assert games["635"].name == "Mavi Ufuk" and games["635"].launch_uri == "uplay://launch/635/0"
    assert games["635"].install_dir == "D:\\Ubisoft Games\\Mavi Ufuk"
    assert games["720"].name == "Adsız Oyun"


def test_refresh_library_includes_new_stores(fake_registry, tmp_path, monkeypatch):
    monkeypatch.setattr("pwrhub.scanners.steam.find_steam_root", lambda: None)
    monkeypatch.setattr("pwrhub.scanners.epic.find_manifests_dir", lambda: None)
    fake_registry[f"{GOG}\\1"] = {"gameName": "G", "path": "C:\\G", "exe": "C:\\G\\g.exe"}
    fake_registry[f"{UBI}\\2"] = {"InstallDir": "C:/U"}
    db = Database(tmp_path / "s.db")
    refresh_library(db)
    assert sorted((g.source, g.name) for g in db.list_games()) == [(SOURCE_GOG, "G"), (SOURCE_UBISOFT, "U")]
    db.close()


def test_launch_options_survive_rescan_and_are_used(tmp_path, monkeypatch):
    exe = make_exe(tmp_path / "Oyun" / "oyun.exe")
    db = Database(tmp_path / "o.db")
    db.sync_source(SOURCE_GOG, [Game(source=SOURCE_GOG, source_id="1", name="O", install_dir=str(exe.parent),
                                     exe_path=str(exe), launch_args="-a")])
    game = db.list_games()[0]
    db.set_launch_options(game.id, "  -fullscreen  ", run_as_admin=False, use_game_mode=False)
    db.sync_source(SOURCE_GOG, [Game(source=SOURCE_GOG, source_id="1", name="O", install_dir=str(exe.parent),
                                     exe_path=str(exe), launch_args="-b")])
    game = db.list_games()[0]
    assert (game.launch_args, game.custom_args, game.use_game_mode) == ("-b", "-fullscreen", False)
    assert game.effective_args == "-b -fullscreen"

    calls = []
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, cwd: calls.append((args, cwd)) or "proc")
    assert launcher.launch(game) == "proc"
    assert calls[0][0] == build_args(str(exe), "-b -fullscreen") and calls[0][1] == str(exe.parent)
    db.close()


def test_run_as_admin_uses_windows_elevation(tmp_path, monkeypatch):
    exe = make_exe(tmp_path / "admin.exe")
    game = Game(source=SOURCE_MANUAL, source_id="x", name="A", exe_path=str(exe), custom_args="-x",
                run_as_admin=True)
    started = []
    monkeypatch.setattr(launcher.sys, "platform", "win32")
    monkeypatch.setattr(launcher.os, "startfile", lambda *a: started.append(a), raising=False)
    assert launcher.launch(game) is None
    assert started == [(str(exe), "runas", "-x", str(exe.parent))]


def test_gog_falls_back_to_exe_value_and_keeps_working_dir(fake_registry, monkeypatch):
    present = {"C:\\GOG\\Oyun", "C:\\GOG\\Oyun\\oyun.exe"}
    monkeypatch.setattr("pwrhub.scanners.gog._exists", lambda path: path in present)
    fake_registry[f"{GOG}\\1"] = {   # ayrıştırılan yol diskte yok -> exe değerine dön
        "gameName": "Oyun", "path": "C:\\GOG\\Oyun", "exe": "C:\\GOG\\Oyun\\oyun.exe",
        "launchCommand": "C:\\GOG\\Oyun\\yok.exe -x", "launchParam": "-y", "workingDir": "C:\\GOG\\Oyun",
    }
    fake_registry[f"{GOG}\\2"] = {   # klasörü silinmiş oyun
        "gameName": "Silinmiş", "path": "C:\\GOG\\Silinmis", "exe": "C:\\GOG\\Silinmis\\s.exe",
    }
    [game] = scan_gog()
    assert (game.exe_path, game.launch_args, game.working_dir) == ("C:\\GOG\\Oyun\\oyun.exe", "-y", "C:\\GOG\\Oyun")


def test_launcher_uses_working_dir(tmp_path, monkeypatch):
    exe = make_exe(tmp_path / "Oyun" / "DOSBOX" / "dosbox.exe")
    calls = []
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, cwd: calls.append(cwd) or "proc")
    game = Game(source=SOURCE_GOG, source_id="1", name="O", exe_path=str(exe), working_dir=str(tmp_path / "Oyun"))
    launcher.launch(game)
    game.working_dir = str(tmp_path / "olmayan")          # yoksa exe'nin klasörü
    launcher.launch(game)
    assert calls == [str(tmp_path / "Oyun"), str(exe.parent)]


def test_build_args_survives_unbalanced_quote():
    if sys.platform != "win32":
        assert build_args("/a/o", '-name "Kayıt') == ["/a/o", "-name", '"Kayıt']


def test_split_command_prefers_existing_file_for_dotted_folders():
    command = "C:\\Games\\Site.com Collection\\Game\\game.exe -nointro"
    real = "C:\\Games\\Site.com Collection\\Game\\game.exe"
    assert split_command(command, exists=lambda p: p == real) == (real, "-nointro")
    assert split_command(command, exists=lambda p: False)[0] == "C:\\Games\\Site.com"   # bulunamazsa ilk aday


def test_cancelled_uac_prompt_is_silent(tmp_path, monkeypatch):
    exe = make_exe(tmp_path / "admin.exe")
    game = Game(source=SOURCE_MANUAL, source_id="x", name="A", exe_path=str(exe), run_as_admin=True)
    monkeypatch.setattr(launcher.sys, "platform", "win32")

    def cancelled(*args):
        error = OSError("İşlem kullanıcı tarafından iptal edildi")
        error.winerror = 1223
        raise error

    monkeypatch.setattr(launcher.os, "startfile", cancelled, raising=False)
    with pytest.raises(launcher.LaunchCancelled):              # hata değil, "başlatılmadı" bilgisi
        launcher.launch(game)

    def denied(*args):
        error = OSError("erişim engellendi")
        error.winerror = 5
        raise error

    monkeypatch.setattr(launcher.os, "startfile", denied, raising=False)
    with pytest.raises(launcher.LaunchError, match="yönetici olarak"):
        launcher.launch(game)


def test_store_fallback_ignores_manual_only_options(tmp_path, monkeypatch):
    exe = make_exe(tmp_path / "Epic" / "oyun.exe")
    game = Game(source="epic", source_id="x", name="O", launch_uri="com.epicgames.launcher://x",
                exe_path=str(exe), launch_args="-epic", custom_args="-windowed", run_as_admin=True)

    def no_launcher(_uri):
        raise OSError("başlatıcı yok")

    calls = []
    monkeypatch.setattr(launcher, "_open_uri", no_launcher)
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, cwd: calls.append(args) or "proc")
    assert launcher.launch(game) == "proc"
    assert calls == [build_args(str(exe), "-epic")]          # -windowed ve yönetici kullanılmadı
