"""Rockstar Games Launcher ile kurulan oyunları (GTA V, Red Dead Redemption 2...) bulur.

Rockstar Games Launcher her oyun için "Program Ekle/Kaldır" kaydı yazar;
kaldırma komutu başlatıcının kendi kaldırıcısını gösterir:
    "...\\Rockstar Games\\Launcher\\uninstall.exe" -uninstall=gta5
Oyunlar kendi açılış dosyasından başlatılır; bu dosya Rockstar Games
Launcher'ı açıp girişi yaptırır (ör. GTA V için PlayGTAV.exe).
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from pwrhub.models import SOURCE_ROCKSTAR, Game
from pwrhub.scanners import uninstall
from pwrhub.scanners.ea import _other_store
from pwrhub.scanners.folder import best_exe

log = logging.getLogger(__name__)

_ID = re.compile(r"-uninstall=(\S+)", re.IGNORECASE)
# Bilinen oyunların açılış dosyaları (başlatıcıyı çağıran küçük dosyalar).
_LAUNCHERS = {
    "gta5": "PlayGTAV.exe",
    "gtav": "PlayGTAV.exe",
    "gta5_enhanced": "PlayGTAV.exe",
    "rdr2": "RDR2.exe",
    "gtasa_de": "SanAndreas.exe",
    "gta3_de": "GTA3.exe",
    "gtavc_de": "ViceCity.exe",
    "lanoire": "LANoire.exe",
    "mp3": "MaxPayne3.exe",
    "bully": "Bully.exe",
}
_SKIP_NAMES = ("rockstar games launcher", "rockstar games social club")


def scan_rockstar() -> list[Game]:
    games: dict[str, Game] = {}
    for _key, data in uninstall.entries():
        command = str(data.get("uninstallstring", "") or "")
        if "rockstar games" not in command.lower() or "launcher" not in command.lower():
            continue
        name = uninstall.text(data, "displayname")
        install = uninstall.text(data, "installlocation")
        if not name or name.lower().startswith(_SKIP_NAMES) or not install:
            continue
        folder = Path(install)
        if not folder.is_dir() or _other_store(folder):
            continue   # Steam/Epic kopyaları kendi mağazalarında listelenir
        found = _ID.search(command)
        title = found.group(1).strip('"').lower() if found else ""
        exe = folder / _LAUNCHERS[title] if title in _LAUNCHERS else None
        if exe is None or not exe.is_file():
            exe = best_exe(folder, name)
        if exe is None:
            continue
        source_id = title or os.path.normcase(str(folder)).lower()
        games.setdefault(source_id, Game(
            source=SOURCE_ROCKSTAR,
            source_id=source_id,
            name=name,
            install_dir=str(folder),
            exe_path=str(exe),
        ))
    if not games:
        log.info("Rockstar Games oyunu bulunamadı.")
    return list(games.values())
