"""Amazon Games (Prime Gaming) ile kurulan oyunları bulur.

Amazon Games uygulaması kurulu oyunları küçük bir SQLite dosyasında tutar:
    %LOCALAPPDATA%\\Amazon Games\\Data\\Games\\Sql\\GameInstallInfo.sqlite
    tablo DbSet: Id, ProductTitle, InstallDirectory, Installed
Oyunlar uygulamanın kendi adresiyle açılır: amazon-games://play/<Id>
Dosya salt okunur açılır; Amazon Games'in verisine hiçbir şey yazılmaz.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from pathlib import Path

from pwrhub.models import SOURCE_AMAZON, Game

log = logging.getLogger(__name__)


def default_database() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    path = Path(base) / "Amazon Games" / "Data" / "Games" / "Sql" / "GameInstallInfo.sqlite"
    return path if path.is_file() else None


def scan_amazon(database: Path | None = None) -> list[Game]:
    database = database or default_database()
    if database is None:
        log.info("Amazon Games bulunamadı.")
        return []
    try:
        conn = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=2)
    except sqlite3.Error as exc:
        log.warning("Amazon Games listesi açılamadı: %s", exc)
        return []
    try:
        rows = conn.execute("SELECT Id, ProductTitle, InstallDirectory, Installed FROM DbSet").fetchall()
    except sqlite3.Error as exc:
        log.warning("Amazon Games listesi okunamadı: %s", exc)
        return []
    finally:
        conn.close()
    games = []
    for game_id, title, folder, installed in rows:
        if not game_id or not title or not folder or not installed:
            continue
        if not Path(folder).is_dir():
            continue
        games.append(Game(
            source=SOURCE_AMAZON,
            source_id=str(game_id),
            name=str(title),
            install_dir=str(folder),
            launch_uri=f"amazon-games://play/{game_id}",
        ))
    return games
