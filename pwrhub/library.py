"""Kütüphane taraması: bütün kaynakları tarar ve veritabanını günceller."""

from __future__ import annotations

import logging

from pwrhub.db import Database
from pwrhub.models import (
    SOURCE_BATTLENET,
    SOURCE_EA,
    SOURCE_EPIC,
    SOURCE_GOG,
    SOURCE_STEAM,
    SOURCE_UBISOFT,
    SOURCE_AMAZON,
    SOURCE_RIOT,
    SOURCE_ROCKSTAR,
    SOURCE_XBOX,
    Game,
)
from pwrhub.scanners import (
    scan_battlenet,
    scan_ea,
    scan_epic,
    scan_exe,
    scan_folder,
    scan_gog,
    scan_steam,
    scan_ubisoft,
    scan_xbox,
    scan_riot,
    scan_rockstar,
    scan_amazon,
)

log = logging.getLogger(__name__)


def scan_manual(paths: list[tuple[str, str]]) -> list[Game]:
    """Kullanıcının eklediği klasör ve .exe'lerdeki oyunları döndürür."""
    games: list[Game] = []
    for path, kind in paths:
        if kind == "exe":
            game = scan_exe(path)
            if game:
                games.append(game)
        else:
            games.extend(scan_folder(path))
    return games


def refresh_library(db: Database) -> None:
    """Steam, Epic, GOG, Ubisoft, EA, Battle.net, Xbox, Riot, Rockstar, Amazon ve elle eklenen yolları tarayıp veritabanına yazar.

    Bir kaynak hata verirse diğerleri yine de taranır ve o kaynağın eski
    kayıtlarına dokunulmaz.
    """
    for source, scan in ((SOURCE_STEAM, scan_steam), (SOURCE_EPIC, scan_epic),
                         (SOURCE_GOG, scan_gog), (SOURCE_UBISOFT, scan_ubisoft),
                         (SOURCE_EA, scan_ea), (SOURCE_BATTLENET, scan_battlenet),
                         (SOURCE_XBOX, scan_xbox), (SOURCE_RIOT, scan_riot),
                         (SOURCE_ROCKSTAR, scan_rockstar), (SOURCE_AMAZON, scan_amazon)):
        try:
            db.sync_source(source, scan())
        except Exception:  # tek bir bozuk dosya bütün taramayı durdurmasın
            log.exception("%s taraması başarısız", source)
    try:
        # Elle eklenenler en sonda: Steam/Epic ile çakışanlar elenebilsin.
        db.sync_manual(scan_manual(db.list_manual_paths()))
    except Exception:
        log.exception("Klasör taraması başarısız")
