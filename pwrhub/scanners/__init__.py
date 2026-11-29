"""Oyun tarayıcıları: Steam, Epic Games, GOG, Ubisoft Connect ve elle eklenen klasörler.

Her tarayıcı yalnızca yerel dosyaları okur; internete bağlanmaz.
"""

from pwrhub.scanners.epic import scan_epic
from pwrhub.scanners.folder import scan_exe, scan_folder
from pwrhub.scanners.gog import scan_gog
from pwrhub.scanners.steam import scan_steam
from pwrhub.scanners.ubisoft import scan_ubisoft

__all__ = ["scan_steam", "scan_epic", "scan_gog", "scan_ubisoft", "scan_folder", "scan_exe"]
