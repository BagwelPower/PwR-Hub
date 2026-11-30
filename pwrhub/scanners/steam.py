"""Steam kütüphanesini yerel dosyalardan bulur.

Adımlar:
  1. Steam'in kurulu olduğu klasörü bul (kayıt defteri, sonra bilinen yollar).
  2. `steamapps/libraryfolders.vdf` içinden bütün kütüphane klasörlerini oku.
  3. Her kütüphanedeki `appmanifest_<appid>.acf` dosyalarından oyunları çıkar.
  4. Kapak resmini Steam'in kendi yerel önbelleğinden al (indirme yapılmaz).
  5. Steam'in kendi tuttuğu oynama sürelerini oku (userdata/<hesap>/config/
     localconfig.vdf). Böylece PwR Hub kurulmadan önce oynanan süreler de görünür.
"""

from __future__ import annotations

import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from pwrhub import vdf
from pwrhub.models import SOURCE_STEAM, Game

log = logging.getLogger(__name__)

# Oyun olmayan Steam bileşenleri (araçlar, çalışma ortamları).
_TOOL_APPIDS = {"228980"}  # Steamworks Common Redistributables
_TOOL_NAME_PREFIXES = ("proton", "steam linux runtime", "steamworks common", "steamvr")

# StateFlags içindeki "tamamen kurulu" biti.
_STATE_FULLY_INSTALLED = 4

# Kapak resmi adayları, tercih sırasıyla (dikey kapak önce).
_COVER_NAMES = ("library_600x900.jpg", "library_capsule.jpg", "header.jpg", "library_header.jpg")


def find_steam_root() -> Path | None:
    """Steam'in kurulu olduğu klasörü döndürür; bulunamazsa None."""
    candidates: list[Path] = []
    if sys.platform == "win32":
        import winreg

        for hive, key, value in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath"),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    candidates.append(Path(winreg.QueryValueEx(handle, value)[0]))
            except OSError:
                pass
        for env in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(env):
                candidates.append(Path(os.environ[env]) / "Steam")
    for path in candidates:
        if (path / "steamapps").is_dir():
            return path
    return None


def library_folders(steam_root: Path) -> list[Path]:
    """Steam'in bütün kütüphane klasörlerini (farklı disklerdekiler dahil) döndürür."""
    folders = [steam_root]
    vdf_path = steam_root / "steamapps" / "libraryfolders.vdf"
    try:
        data = vdf.load(vdf_path)
    except (OSError, vdf.VDFError) as exc:
        log.warning("libraryfolders.vdf okunamadı: %s", exc)
        data = {}
    # Kök anahtar yeni sürümlerde "libraryfolders", eskilerde "LibraryFolders".
    for key, value in data.get("libraryfolders", {}).items():
        if not key.isdigit():
            continue
        # Yeni biçim: "1" { "path" "D:\\SteamLibrary" }   Eski biçim: "1" "D:\\SteamLibrary"
        raw = value.get("path") if isinstance(value, dict) else value
        if raw:
            folders.append(Path(raw))

    unique: list[Path] = []
    seen: set[str] = set()
    for folder in folders:
        norm = os.path.normcase(os.path.normpath(str(folder)))
        if norm not in seen and (folder / "steamapps").is_dir():
            seen.add(norm)
            unique.append(folder)
    return unique


def find_cover(steam_root: Path, appid: str) -> str:
    """Steam'in yerel önbelleğinden kapak resmi yolunu döndürür (yoksa "")."""
    # 1) Kullanıcının Steam'de kendi atadığı dikey kapak
    for grid in steam_root.glob("userdata/*/config/grid"):
        for ext in ("png", "jpg", "jpeg"):
            custom = grid / f"{appid}p.{ext}"
            if custom.is_file():
                return str(custom)

    cache = steam_root / "appcache" / "librarycache"
    app_dir = cache / appid
    for name in _COVER_NAMES:
        # 2) Eski düzen: librarycache/<appid>_library_600x900.jpg
        flat = cache / f"{appid}_{name}"
        if flat.is_file():
            return str(flat)
        # 3) Yeni düzen: librarycache/<appid>/[<hash>/]library_600x900.jpg
        if app_dir.is_dir():
            direct = app_dir / name
            if direct.is_file():
                return str(direct)
            nested = sorted(app_dir.glob(f"*/{name}"))
            if nested:
                return str(nested[0])
    return ""


# SteamID64 ile hesap numarası arasındaki sabit fark (userdata klasör adları hesap numarasıdır).
_STEAMID64_BASE = 76561197960265728


def _localconfigs(steam_root: Path) -> list[Path]:
    """Hesapların localconfig.vdf dosyaları; en son oturum açan hesap önce,
    sonra en son değişenler."""
    configs = list(steam_root.glob("userdata/*/config/localconfig.vdf"))
    if not configs:
        return []

    def modified(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0
    configs.sort(key=modified, reverse=True)
    try:
        users = vdf.load(steam_root / "config" / "loginusers.vdf").get("users", {})
    except (OSError, vdf.VDFError):
        users = {}
    for steamid, info in users.items():
        if isinstance(info, dict) and str(info.get("mostrecent", "0")) == "1" and steamid.isdigit():
            mine = steam_root / "userdata" / str(int(steamid) - _STEAMID64_BASE) / "config" / "localconfig.vdf"
            if mine in configs:
                configs.remove(mine)
                configs.insert(0, mine)
    return configs


# Ayrıştırıcı dosyayı okuyamazsa (beklenmeyen bir karakter vb.) yedek yol:
# her "<appid>" { ... "Playtime" "<dakika>" ... } bloğu doğrudan aranır.
_APP_BLOCK = re.compile(r'"(\d+)"\s*\{([^{}]*)\}')
_FIELD = re.compile(r'"(playtime|lastplayed)"\s*"(\d+)"', re.IGNORECASE)


def _read_apps(path: Path) -> dict[str, dict]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        log.warning("Steam oynama süreleri okunamadı: %s", exc)
        return {}
    try:
        data = vdf.loads(text)
        apps = (data.get("userlocalconfigstore", {}).get("software", {}).get("valve", {})
                .get("steam", {}).get("apps", {}))
        if isinstance(apps, dict) and any(isinstance(v, dict) and "playtime" in v for v in apps.values()):
            return apps
    except vdf.VDFError as exc:
        log.info("localconfig.vdf ayrıştırılamadı (%s); yedek yol deneniyor", exc)
    apps: dict[str, dict] = {}
    for appid, body in _APP_BLOCK.findall(text):
        fields = {name.lower(): value for name, value in _FIELD.findall(body)}
        if "playtime" in fields:
            apps[appid] = fields
    return apps


def playtimes(steam_root: Path) -> dict[str, tuple[int, str]]:
    """Steam'in kaydettiği oynama süreleri: appid -> (saniye, son oynanma ISO).
    Birden fazla hesap varsa her oyun için en büyük süre alınır."""
    result: dict[str, tuple[int, str]] = {}
    for path in _localconfigs(steam_root):
        for appid, info in _read_apps(path).items():
            if not isinstance(info, dict):
                continue
            try:
                minutes = int(info.get("playtime", 0) or 0)
                last = int(info.get("lastplayed", 0) or 0)
            except (TypeError, ValueError):
                continue
            if minutes <= 0:
                continue
            stamp = ""
            if last > 0:
                try:
                    stamp = datetime.fromtimestamp(last).isoformat(timespec="seconds")
                except (OverflowError, OSError, ValueError):
                    stamp = ""
            known = result.get(appid)
            if known is None or minutes * 60 > known[0]:
                result[appid] = (minutes * 60, max(stamp, known[1]) if known else stamp)
    log.info("Steam oynama süreleri: %d oyun (%d hesap dosyası)", len(result), len(_localconfigs(steam_root)))
    return result


def _is_tool(appid: str, name: str) -> bool:
    return appid in _TOOL_APPIDS or name.lower().startswith(_TOOL_NAME_PREFIXES)


def scan_steam(steam_root: Path | None = None) -> list[Game]:
    """Kurulu Steam oyunlarını döndürür. Steam yoksa boş liste döner."""
    steam_root = steam_root or find_steam_root()
    if steam_root is None:
        log.info("Steam bulunamadı.")
        return []

    games: dict[str, Game] = {}
    played = playtimes(steam_root)
    for library in library_folders(steam_root):
        steamapps = library / "steamapps"
        for manifest in sorted(steamapps.glob("appmanifest_*.acf")):
            try:
                state = vdf.load(manifest).get("appstate", {})
            except (OSError, vdf.VDFError) as exc:
                log.warning("%s okunamadı: %s", manifest.name, exc)
                continue
            appid = str(state.get("appid", "")).strip()
            name = str(state.get("name", "")).strip()
            installdir = str(state.get("installdir", "")).strip()
            if not appid or not name or _is_tool(appid, name):
                continue

            install_path = steamapps / "common" / installdir
            try:
                flags = int(state.get("stateflags", "0"))
            except ValueError:
                flags = 0
            # İndirmesi hiç başlamamış / silinmiş kayıtları atla.
            if not (flags & _STATE_FULLY_INSTALLED) and not install_path.is_dir():
                continue

            games[appid] = Game(
                source=SOURCE_STEAM,
                source_id=appid,
                name=name,
                install_dir=str(install_path),
                # Steam üzerinden başlatmak; bulut kaydı, DRM ve katmanlar düzgün çalışır.
                launch_uri=f"steam://rungameid/{appid}",
                cover_path=find_cover(steam_root, appid),
                platform_seconds=played.get(appid, (0, ""))[0],
                platform_last_played=played.get(appid, (0, ""))[1],
            )
    return list(games.values())
