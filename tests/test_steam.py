from pwrhub.scanners.steam import library_folders, scan_steam
from tests.conftest import write_manifest


def test_finds_games_in_all_libraries(steam_root):
    games = {g.source_id: g for g in scan_steam(steam_root)}
    assert set(games) == {"730", "1145360"}  # araç (228980) listelenmez
    assert games["730"].name == "Counter-Strike 2"
    assert games["730"].launch_uri == "steam://rungameid/730"
    assert games["730"].install_dir.endswith("Counter-Strike Global Offensive")


def test_covers_from_old_and_new_cache_layout(steam_root):
    games = {g.source_id: g for g in scan_steam(steam_root)}
    assert games["730"].cover_path.endswith("730_library_600x900.jpg")
    assert games["1145360"].cover_path.endswith("library_600x900.jpg")
    assert "abc123" in games["1145360"].cover_path


def test_library_folders_deduplicated(steam_root):
    assert len(library_folders(steam_root)) == 2


def test_old_libraryfolders_format(steam_root, tmp_path):
    third = tmp_path / "Eski"
    write_manifest(third / "steamapps", "620", "Portal 2", "Portal 2")
    (steam_root / "steamapps" / "libraryfolders.vdf").write_text(
        '"LibraryFolders"\n{\n\t"TimeNextStatsReport"\t"1"\n\t"1"\t"%s"\n}\n'
        % str(third).replace("\\", "\\\\"),
        encoding="utf-8",
    )
    assert {g.source_id for g in scan_steam(steam_root)} == {"730", "620"}


def test_skips_uninstalled_and_broken_manifests(steam_root):
    steamapps = steam_root / "steamapps"
    write_manifest(steamapps, "10", "Silinmiş Oyun", "Gone", flags=2)
    (steamapps / "common" / "Gone").rmdir()
    (steamapps / "appmanifest_99.acf").write_text('"AppState" {', encoding="utf-8")
    assert {g.source_id for g in scan_steam(steam_root)} == {"730", "1145360"}


def test_missing_steam_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr("pwrhub.scanners.steam.find_steam_root", lambda: None)
    assert scan_steam() == []


def _localconfig(steam_root, account, apps: dict):
    folder = steam_root / "userdata" / account / "config"
    folder.mkdir(parents=True, exist_ok=True)
    entries = "".join(
        f'\t\t\t\t\t"{appid}"\n\t\t\t\t\t{{\n\t\t\t\t\t\t"Playtime"\t\t"{minutes}"\n'
        f'\t\t\t\t\t\t"LastPlayed"\t\t"{last}"\n\t\t\t\t\t}}\n'
        for appid, (minutes, last) in apps.items())
    (folder / "localconfig.vdf").write_text(
        '"UserLocalConfigStore"\n{\n\t"Software"\n\t{\n\t\t"Valve"\n\t\t{\n\t\t\t"Steam"\n\t\t\t{\n'
        f'\t\t\t\t"apps"\n\t\t\t\t{{\n{entries}\t\t\t\t}}\n\t\t\t}}\n\t\t}}\n\t}}\n}}\n', encoding="utf-8")


def test_reads_steam_playtime_of_most_recent_account(steam_root):
    from datetime import datetime

    _localconfig(steam_root, "111", {"730": (6000, 0)})                     # başka bir hesap
    _localconfig(steam_root, "22", {"730": (20400, 1764528000), "1145360": (0, 0)})
    (steam_root / "config").mkdir(exist_ok=True)
    (steam_root / "config" / "loginusers.vdf").write_text(
        '"users"\n{\n\t"76561197960265750"\n\t{\n\t\t"AccountName"\t"a"\n\t\t"MostRecent"\t"1"\n\t}\n'
        '\t"76561197960265839"\n\t{\n\t\t"MostRecent"\t"0"\n\t}\n}\n', encoding="utf-8")
    games = {g.source_id: g for g in scan_steam(steam_root)}
    assert games["730"].platform_seconds == 20400 * 60                     # 340 saat
    assert games["730"].platform_last_played == datetime.fromtimestamp(1764528000).isoformat(timespec="seconds")
    assert games["1145360"].platform_seconds == 0


def test_store_playtime_is_shown_without_double_counting(steam_root, tmp_path):
    from datetime import datetime, timedelta

    from pwrhub.db import Database
    from pwrhub.models import SOURCE_STEAM

    _localconfig(steam_root, "5", {"730": (600, 0)})                        # Steam'e göre 10 saat
    db = Database(tmp_path / "p.db")
    db.sync_source(SOURCE_STEAM, scan_steam(steam_root))
    cs = next(g for g in db.list_games() if g.source_id == "730")
    assert (cs.total_seconds, cs.tracked_seconds) == (36000, 0)
    start = datetime(2026, 11, 1, 20, 0)
    sid = db.start_session(cs.id, start)
    db.touch_session(sid, start + timedelta(hours=2))                       # PwR Hub 2 saat kaydetti
    cs = db.get_game(cs.id)
    assert (cs.total_seconds, cs.tracked_seconds) == (36000, 7200)          # Steam'in 10 saati bunu zaten içerir
    assert db.top_games(1)[0].id == cs.id and db.total_play_seconds() == 36000

    _localconfig(steam_root, "5", {})                                        # Steam kaydı okunamadı
    db.sync_source(SOURCE_STEAM, scan_steam(steam_root))
    assert db.get_game(cs.id).total_seconds == 36000                         # bilinen süre unutulmaz
    db.close()


def test_playtime_survives_broken_file_and_duplicate_sections(steam_root):
    from pwrhub.scanners.steam import playtimes

    folder = steam_root / "userdata" / "7" / "config"
    folder.mkdir(parents=True)
    # Ayrıştırıcının okuyamayacağı bozuk bir yer var; süreler yine de bulunur.
    (folder / "localconfig.vdf").write_text(
        '"UserLocalConfigStore"\n{\n\t"Software"\n\t{\n\t\t"Valve"\n\t\t{\n\t\t\t"Steam"\n\t\t\t{\n'
        '\t\t\t\t"apps"\n\t\t\t\t{\n\t\t\t\t\t"730"\n\t\t\t\t\t{\n\t\t\t\t\t\t"Playtime"\t\t"1200"\n'
        '\t\t\t\t\t\t"LastPlayed"\t\t"1764528000"\n\t\t\t\t\t}\n\t\t\t\t}\n'
        '\t\t\t\t"Bozuk"\t\t"C:\\yarım\n', encoding="utf-8")
    assert playtimes(steam_root)["730"][0] == 1200 * 60

    # Aynı bölüm iki kez yazılmışsa ("apps" ve "Apps") ikisi birleştirilir.
    (folder / "localconfig.vdf").write_text(
        '"UserLocalConfigStore" { "Software" { "Valve" { "Steam" {'
        ' "apps" { "730" { "Playtime" "50" } }'
        ' "Apps" { "1145360" { "Playtime" "70" } }'
        ' } } } }', encoding="utf-8")
    times = playtimes(steam_root)
    assert times["730"][0] == 3000 and times["1145360"][0] == 4200


def test_playtime_takes_largest_value_across_accounts(steam_root):
    _localconfig(steam_root, "1", {"730": (100, 0)})
    _localconfig(steam_root, "2", {"730": (900, 0), "1145360": (30, 0)})
    from pwrhub.scanners.steam import playtimes

    times = playtimes(steam_root)
    assert times["730"][0] == 900 * 60 and times["1145360"][0] == 30 * 60
