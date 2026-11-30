import pytest

from pwrhub.db import Database
from pwrhub.library import refresh_library
from pwrhub.models import SOURCE_MANUAL, SOURCE_STEAM, Game
from tests.conftest import make_exe


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def steam(appid, name, **kw):
    return Game(source=SOURCE_STEAM, source_id=appid, name=name, **kw)


def test_sync_adds_updates_and_marks_missing(db):
    db.sync_source(SOURCE_STEAM, [steam("1", "A"), steam("2", "B")])
    assert [g.name for g in db.list_games()] == ["A", "B"]

    db.sync_source(SOURCE_STEAM, [steam("1", "A Yeni Ad")])
    assert [g.name for g in db.list_games()] == ["A Yeni Ad"]  # 2 kaldırıldı -> listelenmez

    db.sync_source(SOURCE_STEAM, [steam("1", "A"), steam("2", "B")])
    assert len(db.list_games()) == 2  # yeniden kurulunca geri gelir


def test_user_choices_survive_rescan(db):
    db.sync_source(SOURCE_STEAM, [steam("1", "A", cover_path="steam.jpg"), steam("2", "B")])
    a, b = db.list_games()
    db.set_custom_cover(a.id, "benim.png")
    db.mark_launched(a.id)
    db.set_favorite(a.id, True)
    db.rename_game(a.id, "  Benim Oyunum ")
    db.set_removed(b.id, True)

    db.sync_source(SOURCE_STEAM, [steam("1", "A Yeni", cover_path="steam2.jpg"), steam("2", "B")])
    [game] = db.list_games()                       # kaldırılan B taramayla geri gelmez
    assert game.name == "Benim Oyunum" and game.original_name == "A Yeni"
    assert game.favorite and game.effective_cover == "benim.png" and game.last_launched_at
    assert game.cover_path == "steam2.jpg"
    assert [g.name for g in db.list_removed_games()] == ["B"]

    db.rename_game(a.id, "")                       # boş ad: taramadaki ada döner
    db.set_removed(b.id, False)
    assert sorted(g.name for g in db.list_games()) == ["A Yeni", "B"]


def test_remove_keeps_or_deletes_history(db):
    from datetime import datetime, timedelta

    from pwrhub.models import Sample

    db.sync_source(SOURCE_STEAM, [steam("1", "A"), steam("2", "B")])
    a, b = db.list_games()
    start = datetime(2026, 11, 1, 20, 0)
    for game in (a, b):
        sid = db.start_session(game.id, start)
        db.touch_session(sid, start + timedelta(hours=1))
        db.add_sample(sid, Sample(start, 10, 20, 5))

    db.set_removed(a.id, True)                     # geçmiş korunur
    db.set_removed(b.id, True, delete_history=True)
    assert [s.game_id for s in db.list_sessions()] == [a.id]
    assert db.get_game(a.id).total_seconds == 3600 and db.get_game(b.id).session_count == 0
    assert db.top_games() == []                    # kaldırılanlar listede görünmez
    assert db.conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 1


def test_hidden_games_from_old_version_become_removed(tmp_path):
    import sqlite3

    path = tmp_path / "eski.db"
    old = sqlite3.connect(path)   # 0.1 sürümündeki oyun tablosu
    old.execute("""CREATE TABLE games (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL,
        source_id TEXT NOT NULL, name TEXT NOT NULL, install_dir TEXT NOT NULL DEFAULT '',
        exe_path TEXT NOT NULL DEFAULT '', launch_uri TEXT NOT NULL DEFAULT '',
        cover_path TEXT NOT NULL DEFAULT '', custom_cover TEXT NOT NULL DEFAULT '',
        installed INTEGER NOT NULL DEFAULT 1, hidden INTEGER NOT NULL DEFAULT 0,
        added_at TEXT NOT NULL, last_launched_at TEXT NOT NULL DEFAULT '', UNIQUE (source, source_id))""")
    old.execute("INSERT INTO games (source, source_id, name, hidden, added_at) VALUES ('steam', '1', 'Gizli', 1, 'x')")
    old.execute("INSERT INTO games (source, source_id, name, hidden, added_at) VALUES ('steam', '2', 'Açık', 0, 'x')")
    old.commit()
    old.close()

    db = Database(path)
    assert [g.name for g in db.list_games()] == ["Açık"]
    assert [g.name for g in db.list_removed_games()] == ["Gizli"]
    db.close()
    again = Database(path)                         # ikinci açılışta taşıma tekrar çalışmaz
    again.set_removed(again.list_removed_games()[0].id, False)
    again.close()
    assert len(Database(path).list_games()) == 2


def test_readding_a_folder_restores_removed_games(db, tmp_path):
    from pwrhub.library import scan_manual

    make_exe(tmp_path / "Oyunlar" / "Celeste" / "Celeste.exe")
    make_exe(tmp_path / "Oyunlar" / "Hades" / "Hades.exe")
    db.add_manual_path(str(tmp_path / "Oyunlar"), "folder")
    db.sync_manual(scan_manual(db.list_manual_paths()))
    celeste = next(g for g in db.list_games() if g.name == "Celeste")
    db.set_removed(celeste.id, True)
    db.restore_manual_under(str(tmp_path / "Başka"))     # ilgisiz yol: değişmez
    assert len(db.list_games()) == 1
    db.restore_manual_under(str(tmp_path / "Oyunlar"))
    assert len(db.list_games()) == 2


def test_export_csv_and_cleanup_old_samples(db, tmp_path):
    from datetime import datetime, timedelta

    from pwrhub.export import write_sessions_csv
    from pwrhub.models import Sample

    db.sync_source(SOURCE_STEAM, [steam("1", "Çınar Vadisi")])
    game = db.list_games()[0]
    old = datetime(2026, 1, 5, 20, 0)
    new = datetime(2026, 11, 20, 21, 30)
    for start, minutes, score in ((old, 90, 12), (new, 45, None)):
        sid = db.start_session(game.id, start)
        db.touch_session(sid, start + timedelta(minutes=minutes))
        db.set_session_score(sid, score)
        for i in range(10):
            db.add_sample(sid, Sample(start + timedelta(seconds=3 * i), 10, 20, 5))

    path = tmp_path / "gecmis.csv"
    assert write_sessions_csv(db, path) == 2
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")          # Excel Türkçe harfleri doğru göstersin
    lines = raw.decode("utf-8-sig").splitlines()
    assert lines[0] == "Oyun;Kaynak;Başlangıç;Bitiş;Süre (dakika);Zorlanma notu"
    assert lines[1] == "Çınar Vadisi;Steam;2026-01-05 20:00;2026-01-05 21:30;90;12"
    assert lines[2].endswith(";45;")

    cutoff = datetime(2026, 6, 1)
    assert db.count_samples_before(cutoff) == (1, 10)
    assert db.delete_samples_before(cutoff) == 10
    assert db.count_samples_before(cutoff) == (0, 0)
    assert len(db.list_sessions()) == 2 and db.list_sessions()[1].strain_score == 12   # notlar korunur
    assert db.size_bytes() > 0


def test_manual_games_skip_steam_duplicates(db, tmp_path):
    shared = str(tmp_path / "common" / "Hades")
    db.sync_source(SOURCE_STEAM, [steam("1", "Hades", install_dir=shared)])
    db.sync_manual([
        Game(source=SOURCE_MANUAL, source_id="a", name="Hades", install_dir=shared),
        Game(source=SOURCE_MANUAL, source_id="b", name="Celeste", install_dir=str(tmp_path / "Celeste")),
    ])
    assert sorted((g.source, g.name) for g in db.list_games()) == [
        ("manual", "Celeste"), ("steam", "Hades"),
    ]


def test_refresh_library_end_to_end(db, tmp_path, steam_root, epic_manifests, monkeypatch):
    monkeypatch.setattr("pwrhub.scanners.steam.find_steam_root", lambda: steam_root)
    monkeypatch.setattr("pwrhub.scanners.epic.find_manifests_dir", lambda: epic_manifests)
    make_exe(tmp_path / "Oyunlar" / "Celeste" / "Celeste.exe")
    db.add_manual_path(str(tmp_path / "Oyunlar"), "folder")

    refresh_library(db)
    assert {g.name for g in db.list_games()} == {
        "Counter-Strike 2", "Hades", "Rocket League", "Celeste",
    }

    db.remove_manual_path(str(tmp_path / "Oyunlar"))
    refresh_library(db)
    assert "Celeste" not in {g.name for g in db.list_games()}


def test_store_scan_adopts_manually_added_game(db, tmp_path):
    from datetime import datetime

    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_GOG

    folder = tmp_path / "GOG Games" / "Witcher"
    make_exe(folder / "witcher.exe")
    db.add_manual_path(str(tmp_path / "GOG Games"), "folder")
    db.sync_manual(scan_manual(db.list_manual_paths()))
    manual = db.list_games()[0]
    db.rename_game(manual.id, "Benim Witcher'ım")
    db.set_favorite(manual.id, True)
    sid = db.start_session(manual.id, datetime(2026, 11, 1, 20, 0))
    db.touch_session(sid, datetime(2026, 11, 1, 22, 0))

    # Güncellemeden sonra GOG tarayıcısı aynı oyunu buldu.
    gog = Game(source=SOURCE_GOG, source_id="1207664643", name="The Witcher", install_dir=str(folder),
               exe_path=str(folder / "witcher.exe"))
    db.sync_source(SOURCE_GOG, [gog])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    [game] = db.list_games()
    assert game.id == manual.id and game.source == SOURCE_GOG and game.source_id == "1207664643"
    assert game.name == "Benim Witcher'ım" and game.favorite and game.total_seconds == 7200
    assert db.conn.execute("SELECT COUNT(*) FROM games").fetchone()[0] == 1


def test_adoption_handles_subfolder_exe_and_multiple_rows(db, tmp_path):
    from datetime import datetime

    from pwrhub.models import SOURCE_GOG
    from pwrhub.scanners.folder import scan_exe

    root = tmp_path / "The Witcher 3"
    game_exe = make_exe(root / "bin" / "x64" / "witcher3.exe")
    launcher_exe = make_exe(root / "Mods" / "skse_loader.exe")      # alt klasördeki araç
    db.add_manual_path(str(game_exe), "exe")
    db.add_manual_path(str(launcher_exe), "exe")
    db.sync_manual([scan_exe(game_exe), scan_exe(launcher_exe)])
    rows = {g.exe_path: g for g in db.list_games()}
    played = rows[str(game_exe)]
    for hour, game in ((18, played), (20, played), (22, rows[str(launcher_exe)])):
        sid = db.start_session(game.id, datetime(2026, 11, 1, hour, 0))
        db.touch_session(sid, datetime(2026, 11, 1, hour, 30))

    gog = Game(source=SOURCE_GOG, source_id="1207664643", name="The Witcher 3", install_dir=str(root),
               exe_path=str(game_exe))
    db.sync_source(SOURCE_GOG, [gog])
    from pwrhub.library import scan_manual
    db.sync_manual(scan_manual(db.list_manual_paths()))
    games = {g.source: g for g in db.list_games()}
    assert set(games) == {SOURCE_GOG, "manual"}
    game = games[SOURCE_GOG]                                           # alt klasördeki exe taşındı
    assert game.id == played.id and game.session_count == 2
    tool = games["manual"]                                             # oyunun klasöründeki araç ayrı kaldı
    assert tool.exe_path == str(launcher_exe) and tool.session_count == 1


def test_duplicate_manual_rows_of_same_game_are_merged(db, tmp_path):
    from datetime import datetime

    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_GOG
    from pwrhub.scanners.folder import scan_exe

    root = tmp_path / "Lib" / "Hades"
    exe = make_exe(root / "Hades.exe")
    db.add_manual_path(str(tmp_path / "Lib"), "folder")        # klasör olarak
    db.add_manual_path(str(exe), "exe")                         # ve tek exe olarak eklenmiş
    db.sync_manual(scan_manual(db.list_manual_paths()))
    assert len(db.list_games()) == 2
    for hour, game in zip((18, 20), db.list_games()):
        sid = db.start_session(game.id, datetime(2026, 11, 1, hour, 0))
        db.touch_session(sid, datetime(2026, 11, 1, hour, 30))
    db.sync_source(SOURCE_GOG, [Game(source=SOURCE_GOG, source_id="9", name="Hades", install_dir=str(root),
                                     exe_path=str(exe))])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    [game] = db.list_games()
    assert game.source == SOURCE_GOG and game.session_count == 2
    assert scan_exe(exe).source_id != game.source_id


def test_tool_inside_steam_game_folder_stays_in_library(db, tmp_path):
    from pwrhub.scanners.folder import scan_exe

    game_dir = tmp_path / "steamapps" / "common" / "Cyberpunk 2077"
    tool = make_exe(game_dir / "bin" / "x64" / "REDprelauncher.exe")
    root_exe = make_exe(game_dir / "Cyberpunk2077.exe")
    db.sync_source(SOURCE_STEAM, [steam("1091500", "Cyberpunk 2077", install_dir=str(game_dir))])
    db.sync_manual([scan_exe(tool), scan_exe(root_exe)])
    names = sorted(g.name for g in db.list_games())
    # Alt klasördeki araç ayrı kalır; ana klasördeki exe Steam oyununun kendisi sayılır.
    assert names == ["Cyberpunk 2077", "REDprelauncher"]


def test_same_game_rule_edge_cases(db, tmp_path):
    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_EPIC, SOURCE_UBISOFT
    from pwrhub.scanners.folder import scan_exe

    # Epic: kullanıcı kök klasördeki başlatıcı exe'yi eklemiş, Epic alt klasördekini bildiriyor.
    epic_dir = tmp_path / "Epic" / "Oyun"
    root_exe = make_exe(epic_dir / "Oyun.exe")
    shipping = make_exe(epic_dir / "Oyun" / "Binaries" / "Win64" / "Oyun-Win64-Shipping.exe")
    db.add_manual_path(str(root_exe), "exe")
    # Geniş klasör: bozuk bir Ubisoft kaydı tüm oyun klasörünü gösteriyor.
    lib = tmp_path / "Games"
    make_exe(lib / "A" / "a.exe")
    make_exe(lib / "B" / "b.exe")
    db.add_manual_path(str(lib), "folder")
    db.sync_manual(scan_manual(db.list_manual_paths()))
    assert len(db.list_games()) == 3

    db.sync_source(SOURCE_EPIC, [Game(source=SOURCE_EPIC, source_id="oyun", name="Oyun", install_dir=str(epic_dir),
                                      exe_path=str(shipping))])
    db.sync_source(SOURCE_UBISOFT, [Game(source=SOURCE_UBISOFT, source_id="9", name="Yanlış", install_dir=str(lib))])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    games = sorted((g.source, g.name) for g in db.list_games())
    assert games == [("epic", "Oyun"), ("manual", "A"), ("manual", "B"), ("ubisoft", "Yanlış")]
    assert scan_exe(root_exe)  # dosya yerinde


def test_removed_manual_row_is_not_adopted(db, tmp_path):
    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_GOG

    folder = tmp_path / "Lib" / "Witcher"
    make_exe(folder / "witcher.exe")
    db.add_manual_path(str(tmp_path / "Lib"), "folder")
    db.sync_manual(scan_manual(db.list_manual_paths()))
    db.set_removed(db.list_games()[0].id, True)
    db.sync_source(SOURCE_GOG, [Game(source=SOURCE_GOG, source_id="1", name="The Witcher", install_dir=str(folder))])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    assert [(g.source, g.name) for g in db.list_games()] == [(SOURCE_GOG, "The Witcher")]   # görünür


def test_root_folder_tool_is_not_merged_into_store_game(db, tmp_path):
    from datetime import datetime

    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_GOG

    root = tmp_path / "Games" / "Witcher"
    game_exe = make_exe(root / "witcher.exe")
    editor = make_exe(root / "REDkit.exe")
    db.add_manual_path(str(game_exe), "exe")
    db.add_manual_path(str(editor), "exe")
    db.sync_manual(scan_manual(db.list_manual_paths()))
    by_exe = {g.exe_path: g for g in db.list_games()}
    for hour, exe, minutes in ((18, editor, 120), (21, game_exe, 30)):   # editör daha çok açılmış
        sid = db.start_session(by_exe[str(exe)].id, datetime(2026, 11, 1, hour, 0))
        db.touch_session(sid, datetime(2026, 11, 1, hour, minutes % 60, 0) if minutes < 60
                         else datetime(2026, 11, 1, hour + minutes // 60, 0))
    db.sync_source(SOURCE_GOG, [Game(source=SOURCE_GOG, source_id="1", name="The Witcher", install_dir=str(root),
                                     exe_path=str(game_exe))])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    games = {g.source: g for g in db.list_games()}
    assert games[SOURCE_GOG].id == by_exe[str(game_exe)].id and games[SOURCE_GOG].total_seconds == 1800
    assert games["manual"].exe_path == str(editor) and games["manual"].total_seconds == 7200


def test_similar_name_rule():
    from pwrhub.db import _similar_name

    assert _similar_name("d:\\epic\\oyun\\oyun.exe", "Oyun")
    assert _similar_name("c:\\g\\witcher3.exe", "The Witcher 3")
    assert not _similar_name("c:\\g\\redkit.exe", "The Witcher 3")
    assert not _similar_name("c:\\g\\server.exe", "Hades")
    assert _similar_name("c:\\g\\oyundx12.exe", "Oyun")
    assert not _similar_name("c:\\g\\terrariaserver.exe", "Terraria")
    assert not _similar_name("c:\\g\\arma3server_x64.exe", "Arma 3")
    assert not _similar_name("c:\\g\\game.exe", "Endgame")
    assert _similar_name("/oyunlar/hades/Hades.exe", "Hades")
    assert _similar_name("c:\\g\\doom64.exe", "DOOM 64")
    assert _similar_name("c:\\g\\doom64.exe", "DOOM 64")
    assert not _similar_name("c:\\g\\doom.exe", "DOOM Eternal")


def test_readding_removed_store_game_brings_it_back(db, tmp_path):
    from datetime import datetime

    from pwrhub.library import scan_manual

    root = tmp_path / "steamapps" / "common" / "Hades"
    exe = make_exe(root / "Hades.exe")
    db.sync_source(SOURCE_STEAM, [steam("1145360", "Hades", install_dir=str(root))])
    hades = db.list_games()[0]
    sid = db.start_session(hades.id, datetime(2026, 11, 1, 20, 0))
    db.touch_session(sid, datetime(2026, 11, 1, 21, 0))
    db.set_removed(hades.id, True)                           # Steam kopyası kaldırıldı
    db.sync_source(SOURCE_STEAM, [steam("1145360", "Hades", install_dir=str(root))])
    assert db.list_games() == []                             # kaldırma kalıcı

    db.add_manual_path(str(exe), "exe")                      # kullanıcı oyunu bilerek yeniden ekledi
    db.restore_manual_under(str(exe))
    db.sync_source(SOURCE_STEAM, [steam("1145360", "Hades", install_dir=str(root))])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    [game] = db.list_games()
    assert (game.source, game.total_seconds) == ("steam", 3600)   # geçmişiyle geri geldi, kopya yok



def test_store_identity_survives_uninstall_and_reinstall_elsewhere(db, tmp_path):
    from datetime import datetime

    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_GOG

    folder = tmp_path / "Lib" / "Witcher"
    make_exe(folder / "witcher.exe")
    db.add_manual_path(str(tmp_path / "Lib"), "folder")
    db.sync_source(SOURCE_GOG, [Game(source=SOURCE_GOG, source_id="1", name="The Witcher", install_dir=str(folder))])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    [game] = db.list_games()
    sid = db.start_session(game.id, datetime(2026, 11, 1, 20, 0))
    db.touch_session(sid, datetime(2026, 11, 1, 22, 0))

    db.sync_source(SOURCE_GOG, [])                           # GOG'dan kaldırıldı, dosyalar duruyor
    db.sync_manual(scan_manual(db.list_manual_paths()))
    assert [(g.source, g.total_seconds) for g in db.list_games()] == [("manual", 0)]   # dosyalar duruyor

    elsewhere = tmp_path / "Yeni" / "Witcher"                # başka klasöre yeniden kuruldu
    make_exe(elsewhere / "witcher.exe")
    db.sync_source(SOURCE_GOG, [Game(source=SOURCE_GOG, source_id="1", name="The Witcher",
                                     install_dir=str(elsewhere))])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    games = sorted((g.source, g.total_seconds) for g in db.list_games())
    assert ("gog", 7200) in games                            # geçmiş GOG kaydıyla geri geldi



def test_two_launchers_of_same_game_are_merged(db, tmp_path):
    from datetime import datetime

    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_EPIC

    root = tmp_path / "Epic" / "Oyun"
    main_exe = make_exe(root / "Oyun.exe")
    dx12 = make_exe(root / "OyunDX12.exe")
    shipping = make_exe(root / "Oyun" / "Binaries" / "Win64" / "Oyun-Win64-Shipping.exe")
    db.add_manual_path(str(main_exe), "exe")
    db.add_manual_path(str(dx12), "exe")
    db.sync_manual(scan_manual(db.list_manual_paths()))
    for hour, game in zip((18, 20), sorted(db.list_games(), key=lambda g: g.exe_path)):
        sid = db.start_session(game.id, datetime(2026, 11, 1, hour, 0))
        db.touch_session(sid, datetime(2026, 11, 1, hour, 30))
    for _ in range(2):                                   # ikinci tarama yinelenen kayıt üretmesin
        db.sync_source(SOURCE_EPIC, [Game(source=SOURCE_EPIC, source_id="oyun", name="Oyun",
                                          install_dir=str(root), exe_path=str(shipping))])
        db.sync_manual(scan_manual(db.list_manual_paths()))
    [game] = db.list_games()                             # ikisi de oyunun kendisi: tek kayıt
    assert game.source == SOURCE_EPIC and game.session_count == 2 and game.total_seconds == 3600


def test_upgrade_existing_store_game_absorbs_manual_duplicate(db, tmp_path):
    """0.2'den gelen durum: mağaza oyunu zaten var, aynı oyunun elle eklenmiş kopyası da."""
    from datetime import datetime

    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_EPIC

    root = tmp_path / "Epic" / "Oyun"
    manual_exe = make_exe(root / "Oyun.exe")
    shipping = make_exe(root / "Oyun" / "Binaries" / "Win64" / "Oyun-Win64-Shipping.exe")
    epic = Game(source=SOURCE_EPIC, source_id="oyun", name="Oyun", install_dir=str(root), exe_path=str(shipping))
    db.sync_source(SOURCE_EPIC, [epic])
    db.add_manual_path(str(manual_exe), "exe")
    # 0.2 kuralları bu girişi oluşturup gizlemişti; geçmişi olan bir satır olarak hazırlıyoruz.
    db.sync_source("manual", scan_manual(db.list_manual_paths()))
    manual = next(g for g in db.list_games() if g.source == "manual")
    sid = db.start_session(manual.id, datetime(2026, 11, 1, 20, 0))
    db.touch_session(sid, datetime(2026, 11, 1, 21, 0))

    db.sync_source(SOURCE_EPIC, [epic])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    [game] = db.list_games()
    assert game.source == SOURCE_EPIC and game.total_seconds == 3600   # geçmiş Epic oyununa taşındı


def test_root_tool_of_store_game_without_exe_stays_separate(db, tmp_path):
    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_UBISOFT

    root = tmp_path / "Ubisoft" / "Mavi Ufuk"
    make_exe(root / "MaviUfuk.exe")
    make_exe(root / "ModLauncher.exe")
    db.add_manual_path(str(root / "MaviUfuk.exe"), "exe")
    db.add_manual_path(str(root / "ModLauncher.exe"), "exe")
    db.sync_manual(scan_manual(db.list_manual_paths()))
    db.sync_source(SOURCE_UBISOFT, [Game(source=SOURCE_UBISOFT, source_id="635", name="Mavi Ufuk",
                                         install_dir=str(root), launch_uri="uplay://launch/635/0")])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    assert sorted((g.source, g.name) for g in db.list_games()) == [("manual", "ModLauncher"),
                                                                   ("ubisoft", "Mavi Ufuk")]


def test_removing_store_game_inside_manual_folder_sticks(db, tmp_path):
    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_GOG

    folder = tmp_path / "Games" / "Witcher"
    make_exe(folder / "witcher.exe")
    db.add_manual_path(str(tmp_path / "Games"), "folder")
    gog = Game(source=SOURCE_GOG, source_id="1", name="The Witcher", install_dir=str(folder))
    db.sync_source(SOURCE_GOG, [gog])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    db.set_removed(db.list_games()[0].id, True)
    for _ in range(2):                                   # F5 ile yeniden taranınca geri gelmemeli
        db.sync_source(SOURCE_GOG, [gog])
        db.sync_manual(scan_manual(db.list_manual_paths()))
    assert db.list_games() == []


def test_merge_keeps_favorite_name_and_cover(db, tmp_path):
    from pwrhub.library import scan_manual
    from pwrhub.models import SOURCE_EPIC

    root = tmp_path / "Epic" / "Oyun"
    exe = make_exe(root / "Oyun.exe")
    epic = Game(source=SOURCE_EPIC, source_id="oyun", name="Oyun", install_dir=str(root),
                exe_path=str(root / "Bin" / "Oyun-Shipping.exe"))
    db.sync_source(SOURCE_EPIC, [epic])
    db.add_manual_path(str(exe), "exe")
    db.sync_source("manual", scan_manual(db.list_manual_paths()))     # 0.2'den kalan elle eklenmiş kopya
    manual = next(g for g in db.list_games() if g.source == "manual")
    db.set_favorite(manual.id, True)
    db.rename_game(manual.id, "Benim Oyunum")
    db.set_custom_cover(manual.id, "kapak.png")
    db.sync_source(SOURCE_EPIC, [epic])
    db.sync_manual(scan_manual(db.list_manual_paths()))
    [game] = db.list_games()
    assert (game.source, game.favorite, game.name, game.custom_cover) == ("epic", True, "Benim Oyunum", "kapak.png")
