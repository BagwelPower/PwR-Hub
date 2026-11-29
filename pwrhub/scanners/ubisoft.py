"""Ubisoft Connect ile kurulan oyunları kayıt defterinden bulur.

Kurulum klasörleri:
    HKLM\\SOFTWARE\\WOW6432Node\\Ubisoft\\Launcher\\Installs\\<kimlik>  (InstallDir)
Oyunun adı Windows'un "Program Ekle/Kaldır" kaydından okunur:
    HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Uplay Install <kimlik>
Oyun Ubisoft Connect üzerinden başlatılır (giriş ve bulut kaydı için gerekli).
"""

from __future__ import annotations

import logging
import os
from pathlib import PureWindowsPath

from pwrhub import registry
from pwrhub.models import SOURCE_UBISOFT, Game

log = logging.getLogger(__name__)

INSTALLS_KEY = r"SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs"
# Ubisoft Connect 32 bitlik bir uygulama olduğundan kaydı WOW6432Node altındadır.
UNINSTALL_KEYS = (
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Uplay Install {}",
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Uplay Install {}",
)


def _exists(path: str) -> bool:
    """Klasör diskte var mı? (Windows dışında yollar Windows biçiminde olduğundan
    denetlenemez; geliştirme ortamında hep var sayılır.)"""
    return os.name != "nt" or os.path.isdir(path)


def scan_ubisoft() -> list[Game]:
    games: list[Game] = []
    for game_id in registry.subkeys(registry.HKLM, INSTALLS_KEY):
        install = str(registry.values(registry.HKLM, f"{INSTALLS_KEY}\\{game_id}")
                      .get("installdir", "")).strip()
        if not install:
            continue
        install = str(PureWindowsPath(install.replace("/", "\\")))
        if not _exists(install):
            continue   # kaydı kalmış ama silinmiş oyun
        name = next((str(registry.values(registry.HKLM, key.format(game_id)).get("displayname", "")).strip()
                     for key in UNINSTALL_KEYS
                     if registry.values(registry.HKLM, key.format(game_id)).get("displayname")), "")
        if not name:
            name = PureWindowsPath(install).name or f"Ubisoft oyunu {game_id}"
        games.append(Game(
            source=SOURCE_UBISOFT,
            source_id=game_id,
            name=name,
            install_dir=install,
            launch_uri=f"uplay://launch/{game_id}/0",
        ))
    if not games:
        log.info("Ubisoft Connect oyunu bulunamadı.")
    return games
