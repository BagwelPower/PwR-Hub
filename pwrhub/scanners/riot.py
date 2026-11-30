"""Riot Games oyunlarını (VALORANT, League of Legends, Legends of Runeterra...) bulur.

Riot Client her oyun için "Program Ekle/Kaldır" kaydı yazar:
    anahtar adı:   Riot Game valorant.live
    InstallLocation, DisplayName
    UninstallString: "...\\Riot Client\\RiotClientServices.exe" --uninstall-product=valorant
                     --uninstall-patchline=live
Oyunlar Riot Client'ın kendi komutuyla açılır (giriş ve Vanguard için gerekli):
    RiotClientServices.exe --launch-product=valorant --launch-patchline=live
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from pwrhub.cmdline import split_command
from pwrhub.models import SOURCE_RIOT, Game
from pwrhub.scanners import uninstall

log = logging.getLogger(__name__)

URI_PREFIX = "riotclient:"
_KEY = re.compile(r"^Riot Game (?P<product>[a-z0-9_]+)\.(?P<patchline>[a-z0-9_]+)$", re.IGNORECASE)
_PRODUCT = re.compile(r"--uninstall-product=(\S+)", re.IGNORECASE)
_PATCHLINE = re.compile(r"--uninstall-patchline=(\S+)", re.IGNORECASE)
_CLIENT = "RiotClientServices.exe"


def _exists(path: str) -> bool:
    return os.name != "nt" or os.path.isdir(path)


def scan_riot() -> list[Game]:
    games: dict[str, Game] = {}
    for key, data in uninstall.entries():
        command = str(data.get("uninstallstring", "") or "")
        match = _KEY.match(key)
        if not match and _CLIENT.lower() not in command.lower():
            continue
        product = match.group("product") if match else ""
        patchline = match.group("patchline") if match else ""
        if not product:
            found = _PRODUCT.search(command)
            product = found.group(1).strip('"') if found else ""
            found = _PATCHLINE.search(command)
            patchline = found.group(1).strip('"') if found else "live"
        install = uninstall.text(data, "installlocation")
        if not product or product.lower() == "riot_client" or not install or not _exists(install):
            continue
        source_id = f"{product}.{patchline}".lower()
        if source_id in games:
            continue
        games[source_id] = Game(
            source=SOURCE_RIOT,
            source_id=source_id,
            name=uninstall.text(data, "displayname") or product,
            install_dir=install,
            launch_uri=f"{URI_PREFIX}{product}.{patchline}",
        )
    if not games:
        log.info("Riot Games oyunu bulunamadı.")
    return list(games.values())


def client_exe() -> str:
    """Riot Client'ın dosya yolu (kaldırma kayıtlarından ya da bilinen yerden)."""
    for _key, data in uninstall.entries():
        exe, _args = split_command(str(data.get("uninstallstring", "") or ""))
        if exe.lower().endswith(_CLIENT.lower()) and Path(exe).is_file():
            return exe
    for env in ("SystemDrive", "ProgramFiles"):
        base = os.environ.get(env, "")
        if base:
            candidate = Path(base + ("\\" if env == "SystemDrive" else "")) / "Riot Games" / "Riot Client" / _CLIENT
            if candidate.is_file():
                return str(candidate)
    return ""


def launch_command(uri: str) -> tuple[str, str] | None:
    """riotclient:valorant.live -> (Riot Client yolu, bağımsız değişkenler)."""
    target = uri[len(URI_PREFIX):]
    product, _, patchline = target.partition(".")
    exe = client_exe()
    if not exe or not product:
        return None
    return exe, f"--launch-product={product} --launch-patchline={patchline or 'live'}"
