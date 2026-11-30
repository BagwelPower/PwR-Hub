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
    monkeypatch.setattr("pwrhub.scanners.battlenet._exists", lambda path: True)
    monkeypatch.setattr("pwrhub.scanners.riot._exists", lambda path: True)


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


UNINSTALL64 = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"

EA_NEW = """<?xml version="1.0" encoding="utf-8"?>
<DiPManifest version="4.0">
  <gameTitles>
    <gameTitle locale="de_DE">Sternenfahrt</gameTitle>
    <gameTitle locale="en_US">Star Voyage</gameTitle>
  </gameTitles>
  <contentIDs><contentID>1035052</contentID><contentID>1035053</contentID></contentIDs>
  <runtime>
    <launcher uid="1"><filePath>[HKEY_LOCAL_MACHINE\\SOFTWARE\\EA\\Star\\Install Dir]bin\\star_trial.exe</filePath>
      <trial>1</trial></launcher>
    <launcher uid="2"><filePath>[HKEY_LOCAL_MACHINE\\SOFTWARE\\EA\\Star\\Install Dir]bin\\star.exe</filePath>
      <parameters>-dx12</parameters><trial>0</trial><requires64BitOS>1</requires64BitOS></launcher>
  </runtime>
</DiPManifest>"""

EA_OLD = """<game manifestVersion="3.0">
  <metadata><localeInfo locale="en_US"><title>Old Racer</title></localeInfo></metadata>
  <contentIDs><contentID>71234</contentID></contentIDs>
  <runtime><launcher><filePath>[HKEY_LOCAL_MACHINE\\SOFTWARE\\EA\\Racer\\Install Dir]missing.exe</filePath></launcher></runtime>
</game>"""


def _ea_game(folder, manifest):
    (folder / "__Installer").mkdir(parents=True)
    (folder / "__Installer" / "installerdata.xml").write_text(manifest, encoding="utf-8")


def test_scan_ea_reads_manifests_from_uninstall_and_library(fake_registry, tmp_path):
    from pwrhub.scanners.ea import scan_ea

    star = tmp_path / "Başka" / "Star Voyage"
    _ea_game(star, EA_NEW)
    make_exe(star / "bin" / "star.exe")
    make_exe(star / "bin" / "star_trial.exe")
    fake_registry[f"{UNINSTALL64}\\{{ABC}}"] = {"DisplayName": "Star Voyage™", "InstallLocation": f'"{star}"'}
    fake_registry[f"{UNINSTALL64}\\Not EA"] = {"DisplayName": "Notepad", "InstallLocation": str(tmp_path)}

    library = tmp_path / "EA Games"
    racer = library / "Old Racer"
    _ea_game(racer, EA_OLD)
    make_exe(racer / "Racer.exe", size_kb=4096)
    (library / "Boş klasör").mkdir()
    _ea_game(library / "Epic Kopyası", EA_OLD.replace("71234", "5"))
    (library / "Epic Kopyası" / ".egstore").mkdir()
    steam_copy = tmp_path / "steamapps" / "common" / "Star"
    _ea_game(steam_copy, EA_OLD.replace("71234", "6"))
    make_exe(steam_copy / "s.exe")
    fake_registry[f"{UNINSTALL64}\\Steam EA"] = {"InstallLocation": str(steam_copy)}
    _ea_game(library / "Bozuk", "<bu xml değil")

    games = {g.source_id: g for g in scan_ea(roots=[library, tmp_path / "yok"])}
    assert set(games) == {"1035052", "71234"}
    assert games["1035052"].name == "Star Voyage"
    assert games["1035052"].exe_path == str(star / "bin" / "star.exe")       # deneme sürümü değil
    assert games["1035052"].launch_args == "-dx12" and games["1035052"].launches_exe
    assert games["71234"].name == "Old Racer"
    assert games["71234"].exe_path == str(racer / "Racer.exe")               # tanımdaki dosya yoksa en olası exe


def test_scan_battlenet_uses_launch_codes(fake_registry, tmp_path):
    from pwrhub.scanners.battlenet import scan_battlenet, uid_of

    agent = r'"C:\ProgramData\Battle.net\Agent\Blizzard Uninstaller.exe" --lang=trTR'
    fake_registry[f"{UNINSTALL}\\Overwatch"] = {"DisplayName": "Overwatch", "InstallLocation": "C:\\Games\\Overwatch",
                                               "UninstallString": f"{agent} --uid=prometheus --displayname=\"Overwatch\""}
    other = tmp_path / "Yeni Oyun"
    make_exe(other / "YeniOyun.exe")
    fake_registry[f"{UNINSTALL}\\Yeni"] = {"DisplayName": "Yeni Oyun", "InstallLocation": str(other),
                                          "UninstallString": f'{agent} --uid="yeni_oyun"'}
    fake_registry[f"{UNINSTALL}\\Battle.net"] = {"DisplayName": "Battle.net", "InstallLocation": "C:\\B",
                                                "UninstallString": f"{agent} --uid=battle.net"}
    fake_registry[f"{UNINSTALL}\\Başka"] = {"DisplayName": "Başka", "InstallLocation": "C:\\X",
                                           "UninstallString": "C:\\X\\unins000.exe --uid=x"}
    games = {g.source_id: g for g in scan_battlenet()}
    assert set(games) == {"prometheus", "yeni_oyun"}
    assert games["prometheus"].launch_uri == "battlenet://Pro" and not games["prometheus"].exe_path
    assert games["yeni_oyun"].exe_path == str(other / "YeniOyun.exe") and games["yeni_oyun"].launches_exe
    assert uid_of('x.exe --UID=wow_classic --lang') == "wow_classic"


def test_battlenet_games_start_through_battlenet_app(monkeypatch, tmp_path):
    from pwrhub.models import SOURCE_BATTLENET

    app = make_exe(tmp_path / "Battle.net" / "Battle.net.exe")
    game = Game(source=SOURCE_BATTLENET, source_id="prometheus", name="Overwatch", launch_uri="battlenet://Pro")
    calls, opened = [], []
    monkeypatch.setattr(launcher.sys, "platform", "win32")
    monkeypatch.setattr("pwrhub.scanners.battlenet.battlenet_exe", lambda: str(app))
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda cmd, cwd: calls.append((cmd, cwd)))
    monkeypatch.setattr(launcher, "_open_uri", opened.append)
    assert launcher.launch(game) is None
    assert calls == [(f'"{app}" --exec="launch Pro"', str(app.parent))] and opened == []

    monkeypatch.setattr("pwrhub.scanners.battlenet.battlenet_exe", lambda: "")
    launcher.launch(game)                                  # Battle.net bulunamazsa adres açılır
    assert opened == ["battlenet://Pro"]


XBOX = (r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
        r"\AppModel\Repository\Packages")

GAME_CONFIG = """<?xml version="1.0" encoding="utf-8"?>
<Game configVersion="1">
  <Identity Name="Studio.SkyRacer" Publisher="CN=Studio" Version="1.2.0.0"/>
  <ExecutableList><Executable Name="SkyRacer.exe" TargetDeviceFamily="PC" Id="Game"/></ExecutableList>
  <ShellVisuals DefaultDisplayName="{name}" Square150x150Logo="Assets\\Logo.png" StoreLogo="Assets\\Store.png"/>
</Game>"""

APPX = """<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10">
  <Properties><DisplayName>Sky Racer (manifest)</DisplayName></Properties>
  <Applications><Application Id="{app}" Executable="SkyRacer.exe"/></Applications>
</Package>"""


def test_scan_xbox_finds_only_games_and_builds_shell_uri(fake_registry, tmp_path):
    from pwrhub.scanners.xbox import family_name, scan_xbox

    racer = tmp_path / "XboxGames" / "Sky Racer" / "Content"
    racer.mkdir(parents=True)
    (racer / "MicrosoftGame.config").write_text(GAME_CONFIG.format(name="Sky Racer"), encoding="utf-8")
    (racer / "AppxManifest.xml").write_text(APPX.format(app="SkyRacerApp"), encoding="utf-8")
    make_exe(racer / "SkyRacer.exe")
    (racer / "Assets").mkdir()
    (racer / "Assets" / "Logo.scale-200.png").write_bytes(b"png")

    named_by_resource = tmp_path / "WindowsApps" / "Puzzle"
    named_by_resource.mkdir(parents=True)
    (named_by_resource / "MicrosoftGame.config").write_text(GAME_CONFIG.format(name="ms-resource:Title"),
                                                            encoding="utf-8")
    calculator = tmp_path / "WindowsApps" / "Calculator"      # oyun değil: MicrosoftGame.config yok
    calculator.mkdir(parents=True)
    (calculator / "AppxManifest.xml").write_text(APPX.format(app="App"), encoding="utf-8")

    racer_full = "Studio.SkyRacer_1.2.0.0_x64__8wekyb3d8bbwe"
    fake_registry[f"{XBOX}\\{racer_full}"] = {"PackageRootFolder": str(racer), "DisplayName": "@{x}"}
    fake_registry[f"{XBOX}\\Studio.SkyRacer_1.1.0.0_x64__8wekyb3d8bbwe"] = {"PackageRootFolder": str(racer)}
    fake_registry[f"{XBOX}\\Studio.Puzzle_1.0.0.0_neutral__abc123"] = {"PackageRootFolder": str(named_by_resource),
                                                                       "DisplayName": "Bulmaca Ustası"}
    fake_registry[f"{XBOX}\\Microsoft.WindowsCalculator_11.0_x64__8wekyb3d8bbwe"] = {
        "PackageRootFolder": str(calculator)}
    fake_registry[f"{XBOX}\\Silinmis_1.0_x64__zzz"] = {"PackageRootFolder": str(tmp_path / "yok")}

    games = {g.name: g for g in scan_xbox()}
    assert set(games) == {"Sky Racer", "Bulmaca Ustası"}
    racer_game = games["Sky Racer"]
    assert racer_game.launch_uri == "shell:AppsFolder\\Studio.SkyRacer_8wekyb3d8bbwe!SkyRacerApp"
    assert racer_game.source_id == "studio.skyracer_8wekyb3d8bbwe" and not racer_game.exe_path
    assert racer_game.cover_path.endswith("Logo.scale-200.png")
    # Uygulama kimliği manifest yoksa MicrosoftGame.config'den alınır.
    assert games["Bulmaca Ustası"].launch_uri.endswith("!Game")
    assert family_name("A_1_x64__pub") == "A_pub"


def test_xbox_games_are_tracked_by_install_folder(fake_registry, tmp_path):
    from pwrhub.matching import GameMatcher
    from pwrhub.procscan import ProcInfo
    from pwrhub.scanners.xbox import scan_xbox

    racer = tmp_path / "XboxGames" / "Sky Racer" / "Content"
    racer.mkdir(parents=True)
    (racer / "MicrosoftGame.config").write_text(GAME_CONFIG.format(name="Sky Racer"), encoding="utf-8")
    fake_registry[f"{XBOX}\\Studio.SkyRacer_1_x64__pub"] = {"PackageRootFolder": str(racer)}
    db = Database(tmp_path / "x.db")
    from pwrhub.models import SOURCE_XBOX

    db.sync_source(SOURCE_XBOX, scan_xbox())
    game = db.list_games()[0]
    matcher = GameMatcher([game])
    assert matcher.game_for(ProcInfo(5, "SkyRacer.exe", str(racer / "SkyRacer.exe"))) == game.id
    db.close()


def test_scan_riot_games_and_launch_through_riot_client(fake_registry, tmp_path, monkeypatch):
    from pwrhub.models import SOURCE_RIOT
    from pwrhub.scanners.riot import launch_command, scan_riot

    client = make_exe(tmp_path / "Riot Games" / "Riot Client" / "RiotClientServices.exe")
    fake_registry[f"{UNINSTALL64}\\Riot Game valorant.live"] = {
        "DisplayName": "VALORANT", "InstallLocation": "C:\\Riot Games\\VALORANT\\live",
        "UninstallString": f'"{client}" --uninstall-product=valorant --uninstall-patchline=live'}
    fake_registry[f"{UNINSTALL64}\\Riot Game league_of_legends.live"] = {
        "DisplayName": "League of Legends", "InstallLocation": "C:\\Riot Games\\League of Legends",
        "UninstallString": f'"{client}" --uninstall-product=league_of_legends --uninstall-patchline=live'}
    fake_registry[f"{UNINSTALL64}\\Riot Game Riot_Client."] = {"DisplayName": "Riot Client",
                                                              "UninstallString": f'"{client}" --uninstall'}
    games = {g.source_id: g for g in scan_riot()}
    assert set(games) == {"valorant.live", "league_of_legends.live"}
    assert games["valorant.live"].name == "VALORANT" and not games["valorant.live"].exe_path
    assert launch_command(games["valorant.live"].launch_uri) == (
        str(client), "--launch-product=valorant --launch-patchline=live")

    calls = []
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda args, cwd: calls.append((args, cwd)))
    assert launcher.launch(Game(source=SOURCE_RIOT, source_id="valorant.live", name="VALORANT",
                                launch_uri="riotclient:valorant.live")) is None
    assert calls[0][0] == build_args(str(client), "--launch-product=valorant --launch-patchline=live")


def test_scan_rockstar_uses_known_launch_files(fake_registry, tmp_path):
    from pwrhub.scanners.rockstar import scan_rockstar

    gta = tmp_path / "Rockstar Games" / "Grand Theft Auto V"
    make_exe(gta / "GTA5.exe", size_kb=4096)
    make_exe(gta / "PlayGTAV.exe")
    other = tmp_path / "Rockstar Games" / "Yeni Oyun"
    make_exe(other / "YeniOyun.exe")
    steam_copy = tmp_path / "steamapps" / "common" / "Red Dead Redemption 2"
    make_exe(steam_copy / "RDR2.exe")
    uninstaller = '"C:\\Program Files\\Rockstar Games\\Launcher\\uninstall.exe"'
    fake_registry[f"{UNINSTALL}\\GTA"] = {"DisplayName": "Grand Theft Auto V", "InstallLocation": str(gta),
                                         "UninstallString": f"{uninstaller} -uninstall=gta5"}
    fake_registry[f"{UNINSTALL}\\Yeni"] = {"DisplayName": "Yeni Oyun", "InstallLocation": str(other),
                                          "UninstallString": f"{uninstaller} -uninstall=newgame"}
    fake_registry[f"{UNINSTALL}\\RDR2"] = {"DisplayName": "Red Dead Redemption 2", "InstallLocation": str(steam_copy),
                                          "UninstallString": f"{uninstaller} -uninstall=rdr2"}
    fake_registry[f"{UNINSTALL}\\Launcher"] = {"DisplayName": "Rockstar Games Launcher",
                                              "InstallLocation": str(tmp_path),
                                              "UninstallString": f"{uninstaller}"}
    games = {g.source_id: g for g in scan_rockstar()}
    assert set(games) == {"gta5", "newgame"}                      # Steam kopyası ve başlatıcı yok
    assert games["gta5"].exe_path == str(gta / "PlayGTAV.exe") and games["gta5"].launches_exe
    assert games["newgame"].exe_path == str(other / "YeniOyun.exe")


def test_scan_amazon_reads_install_database_read_only(tmp_path):
    import sqlite3

    from pwrhub.scanners.amazon import scan_amazon

    game_dir = tmp_path / "Amazon Games" / "Library" / "Deniz Feneri"
    game_dir.mkdir(parents=True)
    database = tmp_path / "GameInstallInfo.sqlite"
    conn = sqlite3.connect(database)
    conn.execute("CREATE TABLE DbSet (Id TEXT, ProductTitle TEXT, InstallDirectory TEXT, Installed INTEGER)")
    conn.executemany("INSERT INTO DbSet VALUES (?, ?, ?, ?)", [
        ("amzn1.adg.product.1", "Deniz Feneri", str(game_dir), 1),
        ("amzn1.adg.product.2", "Kaldırılmış", str(tmp_path / "yok"), 1),
        ("amzn1.adg.product.3", "Kurulmamış", str(game_dir), 0),
    ])
    conn.commit()
    conn.close()
    games = scan_amazon(database)
    assert [(g.name, g.launch_uri) for g in games] == [("Deniz Feneri", "amazon-games://play/amzn1.adg.product.1")]
    assert scan_amazon(tmp_path / "bozuk.sqlite") == []
