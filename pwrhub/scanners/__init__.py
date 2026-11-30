"""Oyun tarayıcıları: Steam, Epic Games, GOG, Ubisoft Connect, EA app, Battle.net,
Xbox / Microsoft Store ve elle eklenen klasörler.

Her tarayıcı yalnızca yerel dosyaları okur; internete bağlanmaz.
"""

from pwrhub.scanners.battlenet import scan_battlenet
from pwrhub.scanners.ea import scan_ea
from pwrhub.scanners.epic import scan_epic
from pwrhub.scanners.folder import scan_exe, scan_folder
from pwrhub.scanners.gog import scan_gog
from pwrhub.scanners.steam import scan_steam
from pwrhub.scanners.ubisoft import scan_ubisoft
from pwrhub.scanners.xbox import scan_xbox

__all__ = ["scan_steam", "scan_epic", "scan_gog", "scan_ubisoft", "scan_ea", "scan_battlenet", "scan_xbox", "scan_folder", "scan_exe"]
