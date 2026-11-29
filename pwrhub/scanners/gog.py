"""GOG Galaxy ile kurulan oyunları kayıt defterinden bulur.

GOG her oyun için şu anahtara bir kayıt yazar:
    HKLM\\SOFTWARE\\WOW6432Node\\GOG.com\\Games\\<oyun kimliği>
Değerler: gameName, path (kurulum klasörü), exe, launchCommand, dependsOn (DLC).

GOG oyunları kopya korumasız olduğundan doğrudan .exe'den başlatılır; GOG
Galaxy açık olmasa da çalışır.
"""

from __future__ import annotations

import logging
import os

from pwrhub import registry
from pwrhub.cmdline import split_command
from pwrhub.models import SOURCE_GOG, Game

log = logging.getLogger(__name__)

GAMES_KEYS = (r"SOFTWARE\WOW6432Node\GOG.com\Games", r"SOFTWARE\GOG.com\Games")


def _exists(path: str) -> bool:
    """Yol diskte var mı? (Windows dışında kayıt yolları denetlenemez; var sayılır.)"""
    return os.name != "nt" or os.path.exists(path)


def scan_gog() -> list[Game]:
    games: dict[str, Game] = {}
    for base in GAMES_KEYS:
        for game_id in registry.subkeys(registry.HKLM, base):
            data = registry.values(registry.HKLM, f"{base}\\{game_id}")
            name = str(data.get("gamename", "")).strip()
            path = str(data.get("path", "")).strip()
            if not name or not path or game_id in games:
                continue
            if str(data.get("dependson", "")).strip():
                continue   # ek paket (DLC): ana oyunun parçası
            if not _exists(path):
                continue   # kaydı kalmış ama klasörü silinmiş oyun
            exe, args = split_command(str(data.get("launchcommand", "")))
            fallback = str(data.get("exe", "")).strip()
            if not exe or (not _exists(exe) and fallback and _exists(fallback)):
                # Komut satırı ayrıştırılamadıysa kaydın kendi exe değerini kullan.
                exe, args = fallback, str(data.get("launchparam", "")).strip()
            if not exe:
                continue
            games[game_id] = Game(
                source=SOURCE_GOG,
                source_id=game_id,
                name=name,
                install_dir=path,
                exe_path=exe,
                launch_args=args,
                working_dir=str(data.get("workingdir", "")).strip(),
            )
    if not games:
        log.info("GOG oyunu bulunamadı.")
    return list(games.values())
