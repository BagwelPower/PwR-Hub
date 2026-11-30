"""Battle.net (Blizzard) ile kurulan oyunları bulur.

Battle.net her oyun için "Program Ekle/Kaldır" kaydı yazar; kaldırma komutunda
oyunun kimliği bulunur:
    "...\\Battle.net\\Agent\\Blizzard Uninstaller.exe" --uid=prometheus ...
Bilinen oyunlar Battle.net üzerinden başlatılır (giriş gerekli olduğundan);
tanınmayanlar klasördeki oyun dosyasıyla açılır, o da Battle.net'i çağırır.
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from pwrhub.models import SOURCE_BATTLENET, Game
from pwrhub.scanners import uninstall
from pwrhub.scanners.folder import best_exe

log = logging.getLogger(__name__)

# Kaldırma kaydındaki kimlik -> Battle.net'in başlatma kodu.
LAUNCH_CODES = {
    "wow": "WoW",
    "wow_classic": "WoWC",
    "wow_classic_era": "WoWCE",
    "diablo3": "D3",
    "fenris": "Fen",
    "osi": "OSI",
    "anbs": "ANBS",
    "prometheus": "Pro",
    "hs_beta": "WTCG",
    "heroes": "Hero",
    "s2": "S2",
    "s1": "S1",
    "w3": "W3",
}

_UID = re.compile(r"--uid=(\"[^\"]+\"|\S+)", re.IGNORECASE)


def _exists(path: str) -> bool:
    return os.name != "nt" or os.path.isdir(path)


def uid_of(command: str) -> str:
    """Kaldırma komutundaki oyun kimliği (yoksa boş)."""
    match = _UID.search(command)
    return match.group(1).strip('"').lower() if match else ""


def scan_battlenet() -> list[Game]:
    games: dict[str, Game] = {}
    for _key, data in uninstall.entries():
        command = uninstall.text(data, "uninstallstring")
        if "blizzard" not in command.lower() and "battle.net" not in command.lower():
            continue
        uid = uid_of(str(data.get("uninstallstring", "")))
        if not uid or uid.startswith("battle.net") or uid in games:
            continue   # Battle.net uygulamasının kendisi
        install = uninstall.text(data, "installlocation")
        name = uninstall.text(data, "displayname") or uid
        if not install or not _exists(install):
            continue
        code = LAUNCH_CODES.get(uid, "")
        exe = "" if code else str(best_exe(Path(install), name) or "")
        if not code and not exe:
            continue
        games[uid] = Game(
            source=SOURCE_BATTLENET,
            source_id=uid,
            name=name,
            install_dir=install,
            exe_path=exe,
            launch_uri=f"battlenet://{code}" if code else "",
        )
    if not games:
        log.info("Battle.net oyunu bulunamadı.")
    return list(games.values())


def battlenet_exe() -> str:
    """Battle.net uygulamasının dosya yolu (bulunamazsa boş)."""
    for _key, data in uninstall.entries():
        if uninstall.text(data, "displayname").lower() == "battle.net":
            location = uninstall.text(data, "installlocation")
            if location:
                for name in ("Battle.net.exe", "Battle.net Launcher.exe"):
                    candidate = Path(location) / name
                    if candidate.is_file():
                        return str(candidate)
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        if os.environ.get(env):
            candidate = Path(os.environ[env]) / "Battle.net" / "Battle.net.exe"
            if candidate.is_file():
                return str(candidate)
    return ""
