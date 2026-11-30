"""Oyun tarayıcıları: Steam, Epic Games, GOG, Ubisoft Connect, EA app, Battle.net,
Xbox / Microsoft Store, Riot Games,
Rockstar Games, Amazon Games ve elle eklenen klasörler.

Her tarayıcı yalnızca yerel dosyaları okur; internete bağlanmaz.
"""

from pwrhub.scanners.amazon import scan_amazon
from pwrhub.scanners.battlenet import scan_battlenet
from pwrhub.scanners.ea import scan_ea
from pwrhub.scanners.epic import scan_epic
from pwrhub.scanners.folder import scan_exe, scan_folder
from pwrhub.scanners.gog import scan_gog
from pwrhub.scanners.riot import scan_riot
from pwrhub.scanners.rockstar import scan_rockstar
from pwrhub.scanners.steam import scan_steam
from pwrhub.scanners.ubisoft import scan_ubisoft
from pwrhub.scanners.xbox import scan_xbox

__all__ = ["scan_steam", "scan_epic", "scan_gog", "scan_ubisoft", "scan_ea", "scan_battlenet", "scan_xbox", "scan_riot", "scan_rockstar", "scan_amazon", "scan_folder", "scan_exe"]
