"""Yerel SQLite veritabanı.

Kütüphanedeki oyunlar ve kullanıcının eklediği klasörler burada saklanır.
Dosya yalnızca kullanıcının bilgisayarında durur.
"""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path

from pwrhub.models import SOURCE_MANUAL, Game, Sample, Session

_SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    source           TEXT NOT NULL,
    source_id        TEXT NOT NULL,
    name             TEXT NOT NULL,
    install_dir      TEXT NOT NULL DEFAULT '',
    exe_path         TEXT NOT NULL DEFAULT '',
    launch_uri       TEXT NOT NULL DEFAULT '',
    cover_path       TEXT NOT NULL DEFAULT '',
    custom_cover     TEXT NOT NULL DEFAULT '',
    installed        INTEGER NOT NULL DEFAULT 1,
    hidden           INTEGER NOT NULL DEFAULT 0,
    added_at         TEXT NOT NULL,
    last_launched_at TEXT NOT NULL DEFAULT '',
    UNIQUE (source, source_id)
);

-- Kullanıcının elle eklediği klasörler ve tek tek seçtiği .exe dosyaları.
CREATE TABLE IF NOT EXISTS manual_paths (
    path TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('folder', 'exe'))
);

-- Oyun oturumları. Oturum başlar başlamaz yazılır ve oyun açıkken `ended_at`
-- düzenli güncellenir; PwR Hub beklenmedik kapansa bile kayıt kaybolmaz.
CREATE TABLE IF NOT EXISTS sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id      INTEGER NOT NULL REFERENCES games (id),
    started_at   TEXT NOT NULL,
    ended_at     TEXT NOT NULL,
    duration_s   INTEGER NOT NULL DEFAULT 0,
    strain_score INTEGER              -- 0-100 zorlanma notu (performans kaydı yoksa NULL)
);
CREATE INDEX IF NOT EXISTS idx_sessions_game ON sessions (game_id, started_at);

-- Oturum sırasında birkaç saniyede bir alınan performans örnekleri.
-- Yüzdeler 0-100 arasıdır ve bütün bilgisayara göredir.
CREATE TABLE IF NOT EXISTS samples (
    session_id    INTEGER NOT NULL REFERENCES sessions (id),
    ts            TEXT NOT NULL,
    cpu           REAL NOT NULL,   -- toplam işlemci kullanımı
    mem           REAL NOT NULL,   -- toplam bellek kullanımı
    disk          REAL NOT NULL,   -- disk meşguliyeti
    game_cpu      REAL NOT NULL,   -- oyunun işlemci payı
    game_mem      REAL NOT NULL,   -- oyunun bellek payı
    game_disk     REAL NOT NULL,   -- oyunun disk okuma+yazma hızı (MB/sn)
    top_cpu_name  TEXT NOT NULL DEFAULT '',  -- oyun dışında en çok işlemci kullanan program
    top_cpu       REAL NOT NULL DEFAULT 0,
    top_mem_name  TEXT NOT NULL DEFAULT '',
    top_mem       REAL NOT NULL DEFAULT 0,
    top_disk_name TEXT NOT NULL DEFAULT '',
    top_disk      REAL NOT NULL DEFAULT 0    -- MB/sn
);
CREATE INDEX IF NOT EXISTS idx_samples_session ON samples (session_id, ts);

-- Kullanıcı ayarları (anahtar -> değer).
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# Sonradan eklenen sütunlar. Eski sürümle oluşturulmuş veritabanlarına açılışta
# eklenir; böylece güncelleme sırasında kullanıcının verisi korunur.
_MIGRATIONS = [
    ("samples", "cpu_core", "REAL NOT NULL DEFAULT 0"),
    ("samples", "gpu", "REAL"),
    ("samples", "game_gpu", "REAL NOT NULL DEFAULT 0"),
    ("samples", "top_gpu_name", "TEXT NOT NULL DEFAULT ''"),
    ("samples", "top_gpu", "REAL NOT NULL DEFAULT 0"),
    ("samples", "gpu_mem", "REAL"),
    ("samples", "game_gpu_mem", "REAL NOT NULL DEFAULT 0"),
    ("samples", "gpu_temp", "REAL"),
    ("samples", "cpu_temp", "REAL"),
    ("samples", "fps", "REAL"),
    ("samples", "fps_low", "REAL"),
    ("samples", "frame_spikes", "INTEGER NOT NULL DEFAULT 0"),
    ("games", "removed", "INTEGER NOT NULL DEFAULT 0"),
    ("games", "favorite", "INTEGER NOT NULL DEFAULT 0"),
    ("games", "custom_name", "TEXT NOT NULL DEFAULT ''"),
    ("games", "launch_args", "TEXT NOT NULL DEFAULT ''"),
    ("games", "working_dir", "TEXT NOT NULL DEFAULT ''"),
    ("games", "custom_args", "TEXT NOT NULL DEFAULT ''"),
    ("games", "run_as_admin", "INTEGER NOT NULL DEFAULT 0"),
    ("games", "use_game_mode", "INTEGER NOT NULL DEFAULT 1"),
    ("games", "platform_seconds", "INTEGER NOT NULL DEFAULT 0"),
    ("games", "platform_last_played", "TEXT NOT NULL DEFAULT ''"),
]

_GAME_COLUMNS = (
    "g.id, g.source, g.source_id, g.name, g.install_dir, g.exe_path, g.launch_uri, "
    "g.cover_path, g.custom_cover, g.installed, g.hidden, g.added_at, g.last_launched_at, "
    "g.removed, g.favorite, g.custom_name, g.launch_args, g.working_dir, g.custom_args, g.run_as_admin, "
    "g.use_game_mode, g.platform_seconds, g.platform_last_played, "
    "COALESCE(st.total_seconds, 0) AS total_seconds, "
    "COALESCE(st.session_count, 0) AS session_count, "
    "COALESCE(st.last_played_at, '') AS last_played_at"
)

# Her oyunun oynanma özetini oyun satırına ekleyen sorgu parçası.
_GAME_FROM = """
    FROM games g
    LEFT JOIN (
        SELECT game_id,
               SUM(duration_s) AS total_seconds,
               COUNT(*)        AS session_count,
               MAX(ended_at)   AS last_played_at
        FROM sessions GROUP BY game_id
    ) st ON st.game_id = g.id
"""

_SAMPLE_COLUMNS = (
    "ts", "cpu", "mem", "disk", "game_cpu", "game_mem", "game_disk",
    "top_cpu_name", "top_cpu", "top_mem_name", "top_mem", "top_disk_name", "top_disk",
    "cpu_core", "gpu", "game_gpu", "top_gpu_name", "top_gpu",
    "gpu_mem", "game_gpu_mem", "gpu_temp", "cpu_temp", "fps", "fps_low", "frame_spikes",
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _norm(path: str) -> str:
    """Yolları karşılaştırmak için ortak biçim."""
    return os.path.normcase(os.path.normpath(path)).lower() if path else ""


# Aynı oyunun farklı başlatıcılarında exe adının sonuna eklenen sözcükler.
_EXE_SUFFIXES = ("launcher", "win64", "win32", "x64", "x86", "dx11", "dx12", "vulkan", "64", "32")


def _similar_name(exe: str, game_name: str) -> bool:
    """Exe'nin adı oyunun kendi adı mı?

    "Hades.exe" ~ "Hades", "Witcher3.exe" ~ "The Witcher 3", "OyunDX12.exe" ~
    "Oyun"; ama "TerrariaServer.exe" !~ "Terraria", "REDkit.exe" !~ "The Witcher 3",
    "Game.exe" !~ "Endgame". Bulanık benzerlik kullanılmaz: sunucu, editör gibi
    araçlar oyunun kendisi sanılmasın.
    """
    filename = re.split(r"[\\/]", exe)[-1]   # her iki ayraç da (Windows yolları her ortamda)
    stem = re.sub(r"[^a-z0-9]", "", os.path.splitext(filename)[0].lower())
    name = re.sub(r"[^a-z0-9]", "", game_name.lower())
    stems, names = {stem, _strip_suffixes(stem)}, {name, _strip_suffixes(name)}
    for s_ in stems:
        for n in names:
            if len(s_) < 3 or not n:
                continue
            if s_ == n:
                return True
            # Oyun adının başında "the" gibi sözcükler olabilir: "witcher3" ~ "thewitcher3".
            if n.endswith(s_) and len(s_) >= 0.7 * len(n):
                return True
    return False


def _strip_suffixes(text: str) -> str:
    """Bilinen başlatıcı eklerini sondan atar: "oyundx12" -> "oyun"."""
    changed = True
    while changed:
        changed = False
        for suffix in _EXE_SUFFIXES:
            if text.endswith(suffix) and len(text) > len(suffix) + 2:
                text, changed = text[: -len(suffix)], True
    return text


def _matches(manual_dir: str, manual_exe: str, manual_is_exe: bool,
             store_dir: str, store_exe: str, store_name: str) -> bool:
    """Elle eklenmiş bir giriş, mağazadaki bir oyunla aynı oyun mu? (yollar _norm'lanmış)

    Aynı sayılır:
      - klasör olarak eklenmiş ve klasörü mağaza oyununun klasörünün kendisi;
      - tek .exe olarak eklenmiş ve tam olarak mağazanın çalıştırdığı dosya;
      - tek .exe olarak eklenmiş, oyunun ana klasöründe duruyor ve adı oyunun
        adına benziyor (ör. Epic'te kökteki "Oyun.exe", Steam'de "Hades.exe").
    Alt klasörlerdeki ya da adı benzemeyen programlar (mod başlatıcısı, editör,
    sunucu) ayrı kalır; mağaza kaydı geniş bir klasörü gösterse bile (ör.
    D:\\Games) altındaki başka oyunlarla eşleşmez.
    """
    if not store_dir:
        return False
    if not manual_is_exe:
        return manual_dir == store_dir
    if store_exe and manual_exe == store_exe:
        return True
    return manual_dir == store_dir and _similar_name(manual_exe, store_name)



class Database:
    """Veritabanı erişimini tek yerde toplayan küçük sarmalayıcı."""

    def __init__(self, path: str | Path):
        self.conn = sqlite3.connect(str(path))
        try:
            self._prepare()
        except Exception:
            # Bozuk dosyada bağlantıyı açık bırakma: Windows açık dosyanın
            # taşınmasına izin vermez ve kurtarma başarısız olur.
            self.conn.close()
            raise

    def _prepare(self) -> None:
        """Bağlantı ayarları, tablolar ve sürüm geçişleri."""
        self.conn.row_factory = sqlite3.Row
        # Arayüz, tarama ve izleme ayrı bağlantılardan aynı anda eriştiği için
        # okuma ile yazmanın birbirini bekletmediği WAL kipini kullanıyoruz.
        self.conn.execute("PRAGMA journal_mode = WAL")
        # Her yazmada diski zorla beklememek için. Uygulama çökse de veri
        # bozulmaz; yalnızca elektrik kesilirse son birkaç saniye kaybolabilir.
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self.conn.executescript(_SCHEMA)
        added = set()
        for table, column, definition in _MIGRATIONS:
            existing = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                added.add(column)
        if "removed" in added:
            # 0.1 sürümündeki "gizle" ile 0.2'deki "kaldır" aynı işi görür;
            # gizlenmiş oyunlar kaldırılmış olarak taşınır.
            self.conn.execute("UPDATE games SET removed = 1 WHERE hidden = 1")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------------ oyunlar

    @staticmethod
    def _row_to_game(row: sqlite3.Row) -> Game:
        return Game(
            id=row["id"],
            source=row["source"],
            source_id=row["source_id"],
            name=row["custom_name"] or row["name"],
            original_name=row["name"],
            custom_name=row["custom_name"],
            removed=bool(row["removed"]),
            favorite=bool(row["favorite"]),
            launch_args=row["launch_args"],
            working_dir=row["working_dir"],
            custom_args=row["custom_args"],
            run_as_admin=bool(row["run_as_admin"]),
            use_game_mode=bool(row["use_game_mode"]),
            install_dir=row["install_dir"],
            exe_path=row["exe_path"],
            launch_uri=row["launch_uri"],
            cover_path=row["cover_path"],
            custom_cover=row["custom_cover"],
            installed=bool(row["installed"]),
            hidden=bool(row["hidden"]),
            added_at=row["added_at"],
            last_launched_at=row["last_launched_at"],
            total_seconds=max(row["total_seconds"], row["platform_seconds"]),
            session_count=row["session_count"],
            last_played_at=max(row["last_played_at"], row["platform_last_played"]),
            tracked_seconds=row["total_seconds"],
            platform_seconds=row["platform_seconds"],
            platform_last_played=row["platform_last_played"],
        )

    def list_games(self, include_hidden: bool = False) -> list[Game]:
        """Kütüphanedeki kurulu oyunlar (kaldırılanlar hariç).

        `include_hidden` eski sürümlerle uyumluluk için duruyor; kaldırılan
        oyunlar için `list_removed_games()` kullanılır.
        """
        sql = (f"SELECT {_GAME_COLUMNS} {_GAME_FROM} WHERE g.installed = 1 AND g.removed = 0 "
               "ORDER BY COALESCE(NULLIF(g.custom_name, ''), g.name) COLLATE NOCASE")
        return [self._row_to_game(r) for r in self.conn.execute(sql)]

    def list_removed_games(self) -> list[Game]:
        """Kullanıcının kütüphaneden kaldırdığı oyunlar (geri getirmek için)."""
        sql = (f"SELECT {_GAME_COLUMNS} {_GAME_FROM} WHERE g.removed = 1 "
               "ORDER BY COALESCE(NULLIF(g.custom_name, ''), g.name) COLLATE NOCASE")
        return [self._row_to_game(r) for r in self.conn.execute(sql)]

    def get_game(self, game_id: int) -> Game | None:
        row = self.conn.execute(
            f"SELECT {_GAME_COLUMNS} {_GAME_FROM} WHERE g.id = ?", (game_id,)
        ).fetchone()
        return self._row_to_game(row) if row else None

    def sync_source(self, source: str, games: list[Game]) -> None:
        """Bir kaynağın (steam/epic/manual) tarama sonucunu veritabanına işler.

        - Yeni oyunlar eklenir, var olanların bilgileri güncellenir.
        - Artık bulunmayan oyunlar silinmez, `installed = 0` yapılır; böylece
          oyun yeniden kurulursa geçmiş verisi (ileride istatistikler) korunur.
        - Kullanıcı tercihleri (gizleme, özel kapak, ad) taramayla ezilmez.
        """
        now = _now()
        with self.conn:
            if source != SOURCE_MANUAL:
                self._merge_manual_rows(source, games)
            self.conn.execute("UPDATE games SET installed = 0 WHERE source = ?", (source,))
            for g in games:
                self.conn.execute(
                    """
                    INSERT INTO games (source, source_id, name, install_dir, exe_path,
                                       launch_uri, launch_args, working_dir, cover_path,
                                       platform_seconds, platform_last_played, installed, added_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    ON CONFLICT (source, source_id) DO UPDATE SET
                        name        = excluded.name,
                        install_dir = excluded.install_dir,
                        exe_path    = excluded.exe_path,
                        launch_uri  = excluded.launch_uri,
                        launch_args = excluded.launch_args,
                        working_dir = excluded.working_dir,
                        cover_path  = excluded.cover_path,
                        platform_seconds     = MAX(platform_seconds, excluded.platform_seconds),
                        platform_last_played = MAX(platform_last_played, excluded.platform_last_played),
                        installed   = 1
                    """,
                    (g.source, g.source_id, g.name, g.install_dir, g.exe_path,
                     g.launch_uri, g.launch_args, g.working_dir, g.cover_path,
                     g.platform_seconds, g.platform_last_played, now),
                )

    def _store_games(self) -> list[tuple[str, str, str]]:
        """Elle eklenmiş kopyası gizlenecek mağaza oyunları: kurulu olanlar ve
        kütüphaneden kaldırılmış olanlar (kaldırma kalıcı olsun). (klasör, exe, ad)"""
        return [
            (_norm(row["install_dir"]), _norm(row["exe_path"]), row["name"])
            for row in self.conn.execute(
                "SELECT install_dir, exe_path, name FROM games WHERE source != ? "
                "AND (installed = 1 OR removed = 1) AND install_dir != ''", (SOURCE_MANUAL,))
        ]

    def _merge_manual_rows(self, source: str, games: list[Game]) -> None:
        """Elle eklenmiş girişleri, aynı oyun olan mağaza oyunlarıyla birleştirir
        (bkz. `_matches`). Her taramada çalışır.

        - Mağaza oyunu ilk kez bulunuyorsa elle eklenmiş satır ona dönüştürülür;
          oynama geçmişi, ad, kapak ve ayarlar korunur. Birden çok aday varsa
          önce mağazanın exe'sinin kendisi, sonra klasör olarak eklenen, sonra en
          çok oynanan seçilir.
        - Mağaza oyunu zaten varsa (ya da başka aday kaldıysa) elle eklenmiş
          girişin oynama geçmişi mağaza oyununa taşınır. Bu girişler, aynı kural
          yüzünden kütüphanede de gösterilmez (bkz. sync_manual); veri kaybolmaz.
        """
        rows = self.conn.execute(
            """
            SELECT g.id, g.source_id, g.install_dir, g.exe_path, COALESCE(SUM(s.duration_s), 0) AS played
            FROM games g LEFT JOIN sessions s ON s.game_id = g.id
            WHERE g.source = ? AND g.removed = 0 GROUP BY g.id
            """,
            (SOURCE_MANUAL,),
        ).fetchall()
        if not rows:
            return
        existing = {
            row["source_id"]: row["id"]
            for row in self.conn.execute("SELECT id, source_id FROM games WHERE source = ?", (source,))
        }
        removed = {
            row["source_id"]
            for row in self.conn.execute("SELECT source_id FROM games WHERE source = ? AND removed = 1", (source,))
        }
        used: set[int] = set()
        for g in games:
            if g.source_id in removed:
                continue   # kullanıcı bu mağaza oyununu kütüphaneden kaldırmış: elle eklenene dokunma
            store_dir, store_exe = _norm(g.install_dir), _norm(g.exe_path)
            matching = [
                r for r in rows if r["id"] not in used and _matches(
                    _norm(r["install_dir"]), _norm(r["exe_path"]), r["source_id"] == _norm(r["exe_path"]),
                    store_dir, store_exe, g.name)
            ]
            if not matching:
                continue
            used.update(r["id"] for r in matching)
            target = existing.get(g.source_id)
            if target is None:
                matching.sort(key=lambda r: (bool(store_exe) and _norm(r["exe_path"]) == store_exe,
                                             r["source_id"] != _norm(r["exe_path"]), r["played"]),
                              reverse=True)
                keep, matching = matching[0], matching[1:]
                self.conn.execute("UPDATE games SET source = ?, source_id = ? WHERE id = ?",
                                  (source, g.source_id, keep["id"]))
                target = existing[g.source_id] = keep["id"]
            for row in matching:
                self.conn.execute("UPDATE sessions SET game_id = ? WHERE game_id = ?", (target, row["id"]))
                # Kullanıcının bu girişte yaptığı seçimler de kaybolmasın (hedefte yoksa).
                self.conn.execute(
                    """
                    UPDATE games SET
                        favorite = MAX(favorite, (SELECT favorite FROM games WHERE id = :src)),
                        custom_name = CASE WHEN custom_name = '' THEN
                            (SELECT custom_name FROM games WHERE id = :src) ELSE custom_name END,
                        custom_cover = CASE WHEN custom_cover = '' THEN
                            (SELECT custom_cover FROM games WHERE id = :src) ELSE custom_cover END,
                        last_launched_at = MAX(last_launched_at,
                            (SELECT last_launched_at FROM games WHERE id = :src)),
                        custom_args = CASE WHEN custom_args = '' THEN
                            (SELECT custom_args FROM games WHERE id = :src) ELSE custom_args END,
                        run_as_admin = MAX(run_as_admin, (SELECT run_as_admin FROM games WHERE id = :src)),
                        use_game_mode = MIN(use_game_mode, (SELECT use_game_mode FROM games WHERE id = :src))
                    WHERE id = :dst
                    """,
                    {"src": row["id"], "dst": target},
                )

    def sync_manual(self, games: list[Game]) -> None:
        """Elle eklenen oyunları işler; Steam/Epic'te zaten olanları atlar.

        Kullanıcı Steam kütüphane klasörünü elle de eklerse aynı oyun iki kez
        görünmesin diye kurulum klasörü çakışanlar elenir.
        """
        stores = self._store_games()
        unique: dict[str, Game] = {}
        for g in games:
            folder, exe = _norm(g.install_dir), _norm(g.exe_path)
            is_exe = g.source_id == exe
            # Bir mağaza oyunuyla aynı olan giriş gösterilmez: oyun o mağazanın
            # kaydıyla görünür (geçmişi oraya taşındı) ya da kullanıcı onu
            # kütüphaneden kaldırdı (kaldırma kalıcı olsun).
            if any(_matches(folder, exe, is_exe, s_dir, s_exe, s_name) for s_dir, s_exe, s_name in stores):
                continue
            unique.setdefault(g.source_id, g)
        self.sync_source(SOURCE_MANUAL, list(unique.values()))

    def set_hidden(self, game_id: int, hidden: bool) -> None:
        """Eski adı; `set_removed` ile aynı işi yapar."""
        self.set_removed(game_id, hidden)

    def set_removed(self, game_id: int, removed: bool, delete_history: bool = False) -> None:
        """Oyunu kütüphaneden kaldırır ya da geri getirir.

        Oyun satırı silinmez: silinseydi bir sonraki taramada oyun yeniden
        bulunup kütüphaneye geri gelirdi. Kaldırılan oyun izlenmez ve
        istatistiklerde listelenmez. `delete_history` verilirse oynama geçmişi
        ve performans kayıtları da kalıcı olarak silinir.
        """
        with self.conn:
            self.conn.execute(
                "UPDATE games SET removed = ?, hidden = 0 WHERE id = ?", (int(removed), game_id))
            if removed and delete_history:
                self.conn.execute(
                    "DELETE FROM samples WHERE session_id IN "
                    "(SELECT id FROM sessions WHERE game_id = ?)", (game_id,))
                self.conn.execute("DELETE FROM sessions WHERE game_id = ?", (game_id,))

    def restore_manual_under(self, path: str) -> None:
        """Kullanıcı bir klasörü ya da .exe'yi bilerek yeniden eklediğinde, oradaki
        daha önce kaldırılmış oyunları (elle eklenmiş ya da mağaza) kütüphaneye
        geri getirir; mağaza oyunu geçmişiyle birlikte döner."""
        base = _norm(path)
        inside = base.rstrip(os.sep) + os.sep + "%"
        with self.conn:
            self.conn.execute(
                "UPDATE games SET removed = 0 WHERE source = ? AND (source_id = ? OR source_id LIKE ?)",
                (SOURCE_MANUAL, base, inside),
            )
            for row in self.conn.execute(
                    "SELECT id, install_dir, exe_path, name FROM games WHERE source != ? AND removed = 1",
                    (SOURCE_MANUAL,)).fetchall():
                store_dir = _norm(row["install_dir"])
                if (store_dir == base or store_dir.startswith(inside[:-1])
                        or _matches(os.path.dirname(base), base, True, store_dir, _norm(row["exe_path"]),
                                    row["name"])):
                    self.conn.execute("UPDATE games SET removed = 0 WHERE id = ?", (row["id"],))

    def set_launch_options(self, game_id: int, custom_args: str, run_as_admin: bool,
                           use_game_mode: bool) -> None:
        """Oyun başına başlatma ayarları (taramalar bunları ezmez)."""
        with self.conn:
            self.conn.execute(
                "UPDATE games SET custom_args = ?, run_as_admin = ?, use_game_mode = ? WHERE id = ?",
                (custom_args.strip(), int(run_as_admin), int(use_game_mode), game_id),
            )

    def set_favorite(self, game_id: int, favorite: bool) -> None:
        with self.conn:
            self.conn.execute("UPDATE games SET favorite = ? WHERE id = ?", (int(favorite), game_id))

    def rename_game(self, game_id: int, name: str) -> None:
        """Oyuna kullanıcının seçtiği adı verir; boş ad taramadaki ada döndürür."""
        with self.conn:
            self.conn.execute(
                "UPDATE games SET custom_name = ? WHERE id = ?", (name.strip(), game_id))

    def set_custom_cover(self, game_id: int, path: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE games SET custom_cover = ? WHERE id = ?", (path, game_id))

    def mark_launched(self, game_id: int) -> str:
        """Oyunun son başlatılma zamanını şimdi olarak kaydeder."""
        now = _now()
        with self.conn:
            self.conn.execute(
                "UPDATE games SET last_launched_at = ? WHERE id = ?", (now, game_id)
            )
        return now

    # ------------------------------------------------- elle eklenen yollar

    def add_manual_path(self, path: str, kind: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO manual_paths (path, kind) VALUES (?, ?)", (path, kind)
            )

    def remove_manual_path(self, path: str) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM manual_paths WHERE path = ?", (path,))

    def list_manual_paths(self) -> list[tuple[str, str]]:
        """(yol, tür) listesi; tür 'folder' ya da 'exe'."""
        rows = self.conn.execute("SELECT path, kind FROM manual_paths ORDER BY path")
        return [(r["path"], r["kind"]) for r in rows]

    # ------------------------------------------------------------- oturumlar

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> Session:
        return Session(
            id=row["id"],
            game_id=row["game_id"],
            started_at=datetime.fromisoformat(row["started_at"]),
            ended_at=datetime.fromisoformat(row["ended_at"]),
            duration_s=row["duration_s"],
            strain_score=row["strain_score"],
        )

    def start_session(self, game_id: int, now: datetime) -> int:
        stamp = now.isoformat(timespec="seconds")
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO sessions (game_id, started_at, ended_at) VALUES (?, ?, ?)",
                (game_id, stamp, stamp),
            )
        return cur.lastrowid

    def touch_session(self, session_id: int, now: datetime) -> None:
        """Oturumun bitiş zamanını 'şu an'a çeker (oyun hâlâ açık)."""
        row = self.conn.execute(
            "SELECT started_at FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return
        duration = int((now - datetime.fromisoformat(row["started_at"])).total_seconds())
        with self.conn:
            self.conn.execute(
                "UPDATE sessions SET ended_at = ?, duration_s = ? WHERE id = ?",
                (now.isoformat(timespec="seconds"), max(duration, 0), session_id),
            )

    def set_session_score(self, session_id: int, score: int | None) -> None:
        with self.conn:
            self.conn.execute(
                "UPDATE sessions SET strain_score = ? WHERE id = ?", (score, session_id)
            )

    def delete_session(self, session_id: int) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM samples WHERE session_id = ?", (session_id,))
            self.conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def get_session(self, session_id: int) -> Session | None:
        row = self.conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return self._row_to_session(row) if row else None

    def last_session(self, game_id: int) -> Session | None:
        row = self.conn.execute(
            "SELECT * FROM sessions WHERE game_id = ? ORDER BY ended_at DESC LIMIT 1", (game_id,)
        ).fetchone()
        return self._row_to_session(row) if row else None

    def list_sessions(self, game_id: int | None = None, since: datetime | None = None) -> list[Session]:
        """Oturumları yeniden eskiye döndürür; oyuna ve tarihe göre süzülebilir."""
        sql, args = "SELECT * FROM sessions WHERE 1 = 1", []
        if game_id is not None:
            sql += " AND game_id = ?"
            args.append(game_id)
        if since is not None:
            sql += " AND ended_at >= ?"
            args.append(since.isoformat(timespec="seconds"))
        sql += " ORDER BY started_at DESC"
        return [self._row_to_session(r) for r in self.conn.execute(sql, args)]

    def total_play_seconds(self) -> int:
        """Bütün oyunların toplam oynama süresi: PwR Hub'ın kaydı, mağazanın
        kaydı daha büyükse aradaki fark da eklenir (kaldırılan oyunlar hariç)."""
        row = self.conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN g.removed = 0 "
            "THEN MAX(COALESCE(st.total_seconds, 0), g.platform_seconds) "
            "ELSE COALESCE(st.total_seconds, 0) END), 0) AS total " + _GAME_FROM).fetchone()
        return int(row["total"])

    def top_games(self, limit: int = 10) -> list[Game]:
        """En çok oynanan oyunlar (bilgisayardan silinmiş olanlar dahil,
        kütüphaneden kaldırılanlar hariç)."""
        sql = (
            f"SELECT {_GAME_COLUMNS} {_GAME_FROM} "
            "WHERE MAX(COALESCE(st.total_seconds, 0), g.platform_seconds) > 0 AND g.removed = 0 "
            "ORDER BY MAX(COALESCE(st.total_seconds, 0), g.platform_seconds) DESC LIMIT ?"
        )
        return [self._row_to_game(r) for r in self.conn.execute(sql, (limit,))]

    # ------------------------------------------------------ performans örnekleri

    def add_sample(self, session_id: int, sample: Sample) -> None:
        self.add_samples([(session_id, sample)])

    def add_samples(self, items: list[tuple[int, Sample]]) -> None:
        """Birden fazla örneği tek bir disk yazmasıyla kaydeder."""
        if not items:
            return
        rows = []
        for session_id, sample in items:
            values = [session_id] + [getattr(sample, c) for c in _SAMPLE_COLUMNS]
            values[1] = sample.ts.isoformat(timespec="seconds")
            rows.append(values)
        marks = ", ".join("?" * (len(_SAMPLE_COLUMNS) + 1))
        with self.conn:
            self.conn.executemany(
                f"INSERT INTO samples (session_id, {', '.join(_SAMPLE_COLUMNS)}) VALUES ({marks})",
                rows,
            )

    def list_samples(self, session_id: int) -> list[Sample]:
        rows = self.conn.execute(
            f"SELECT {', '.join(_SAMPLE_COLUMNS)} FROM samples WHERE session_id = ? ORDER BY ts",
            (session_id,),
        )
        samples = []
        for row in rows:
            data = dict(row)
            data["ts"] = datetime.fromisoformat(data["ts"])
            samples.append(Sample(**data))
        return samples

    # ------------------------------------------------------- veri yönetimi

    def export_sessions(self) -> list[dict]:
        """Bütün oturumlar (eskiden yeniye), dışa aktarma için."""
        rows = self.conn.execute(
            """
            SELECT COALESCE(NULLIF(g.custom_name, ''), g.name) AS game, g.source,
                   s.started_at, s.ended_at, s.duration_s, s.strain_score
            FROM sessions s JOIN games g ON g.id = s.game_id
            ORDER BY s.started_at
            """
        )
        return [dict(r) for r in rows]

    def count_samples_before(self, cutoff: datetime) -> tuple[int, int]:
        """Verilen tarihten önce biten oturumların (oturum, ölçüm) sayısı."""
        row = self.conn.execute(
            """
            SELECT COUNT(DISTINCT s.id) AS sessions, COUNT(m.session_id) AS samples
            FROM sessions s JOIN samples m ON m.session_id = s.id
            WHERE s.ended_at < ?
            """,
            (cutoff.isoformat(timespec="seconds"),),
        ).fetchone()
        return row["sessions"], row["samples"]

    def delete_samples_before(self, cutoff: datetime) -> int:
        """Eski oturumların ayrıntılı performans ölçümlerini siler.

        Oturumlar, süreler ve zorlanma notları korunur; yalnızca grafiklerin
        çizildiği ölçümler gider. Silinen ölçüm sayısını döndürür.
        """
        with self.conn:
            cur = self.conn.execute(
                "DELETE FROM samples WHERE session_id IN "
                "(SELECT id FROM sessions WHERE ended_at < ?)",
                (cutoff.isoformat(timespec="seconds"),),
            )
        self.conn.execute("VACUUM")   # boşalan yeri diske geri ver
        return cur.rowcount

    def size_bytes(self) -> int:
        """Veritabanının diskte kapladığı yer."""
        row = self.conn.execute(
            "SELECT page_count * page_size AS size FROM pragma_page_count(), pragma_page_size()"
        ).fetchone()
        return int(row["size"])

    # ------------------------------------------------------------------ ayarlar

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def get_flag(self, key: str, default: bool = False) -> bool:
        """Açık/kapalı türündeki ayarı okur."""
        return self.get_setting(key, "1" if default else "0") == "1"

    def set_flag(self, key: str, value: bool) -> None:
        self.set_setting(key, "1" if value else "0")
