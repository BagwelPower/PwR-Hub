"""EA app (eski adıyla Origin) ile kurulan oyunları bulur.

EA her oyunun klasörüne bir tanım dosyası koyar:
    <oyun klasörü>\\__Installer\\installerdata.xml
Bu dosyada oyunun adı, içerik kimliği ve çalıştırılacak .exe yazar. Oyun
klasörleri iki yerden bulunur: Windows'un "Program Ekle/Kaldır" kayıtları ve
EA app'in indirme klasörleri (varsayılan "C:\\Program Files\\EA Games").

Oyun doğrudan .exe'den başlatılır; EA oyunları gerekirse EA app'i kendisi açar.
"""

from __future__ import annotations

import logging
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from pwrhub.models import SOURCE_EA, Game
from pwrhub.scanners import uninstall
from pwrhub.scanners.folder import best_exe

log = logging.getLogger(__name__)

MANIFEST = Path("__Installer") / "installerdata.xml"
# Oyun adı için tercih edilen diller (sırayla).
_LOCALES = ("tr_TR", "en_US", "en_GB")


def default_roots() -> list[Path]:
    """EA app'in oyun indirdiği klasörler."""
    roots: list[Path] = []
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(env):
            roots.append(Path(os.environ[env]) / "EA Games")
    # Kullanıcı başka bir indirme klasörü seçtiyse ayar dosyasında yazar.
    settings = Path(os.environ.get("LOCALAPPDATA", "")) / "Electronic Arts" / "EA Desktop"
    if os.environ.get("LOCALAPPDATA") and settings.is_dir():
        for ini in settings.glob("user_*.ini"):
            try:
                content = ini.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for match in re.finditer(r"^user\.downloadinplacedir=(.+)$", content, re.MULTILINE):
                roots.append(Path(match.group(1).strip()))
    return roots


def _strip_ns(root: ET.Element) -> None:
    for element in root.iter():
        if isinstance(element.tag, str) and "}" in element.tag:
            element.tag = element.tag.split("}", 1)[1]


def _title(root: ET.Element) -> str:
    titles: dict[str, str] = {}
    for item in root.iter("gameTitle"):              # yeni biçim
        if item.text and item.text.strip():
            titles.setdefault(item.get("locale", ""), item.text.strip())
    for info in root.iter("localeInfo"):              # eski biçim
        title = info.find("title")
        if title is not None and title.text and title.text.strip():
            titles.setdefault(info.get("locale", ""), title.text.strip())
    for locale in _LOCALES:
        if titles.get(locale):
            return titles[locale]
    return next(iter(titles.values()), "")


def _launcher(root: ET.Element, folder: Path) -> tuple[Path | None, str]:
    """Tanımdaki asıl oyun exe'si ve bağımsız değişkenleri. Deneme sürümü ve
    32 bit yedekleri yerine ilk uygun başlatıcı seçilir."""
    options: list[tuple[int, Path, str]] = []
    for launcher in root.iter("launcher"):
        path = (launcher.findtext("filePath") or "").strip()
        if not path:
            continue
        # "[HKEY_LOCAL_MACHINE\...\Install Dir]bin\oyun.exe": köşeli parantez
        # içi oyun klasörünü gösterir.
        relative = path.split("]", 1)[1] if path.startswith("[") and "]" in path else path
        relative = relative.replace("/", "\\").lstrip("\\")
        exe = folder.joinpath(*[p for p in relative.split("\\") if p])
        if not exe.is_file():
            continue
        rank = 0
        if (launcher.findtext("trial") or "0").strip() == "1":
            rank += 2
        if (launcher.findtext("requires64BitOS") or "1").strip() == "0":
            rank += 1
        options.append((rank, exe, (launcher.findtext("parameters") or "").strip()))
    if not options:
        return None, ""
    _rank, exe, args = min(options, key=lambda o: o[0])
    return exe, args


def _game_from_folder(folder: Path, fallback_name: str = "") -> Game | None:
    manifest = folder / MANIFEST
    try:
        root = ET.parse(manifest).getroot()
    except (OSError, ET.ParseError) as exc:
        log.debug("EA tanım dosyası okunamadı (%s): %s", manifest, exc)
        return None
    _strip_ns(root)
    name = _title(root) or fallback_name or folder.name
    exe, args = _launcher(root, folder)
    if exe is None:
        exe = best_exe(folder, name)
        args = ""
    if exe is None:
        return None
    content = next((c.text.strip() for c in root.iter("contentID") if c.text and c.text.strip()), "")
    return Game(
        source=SOURCE_EA,
        source_id=content or folder.name.lower(),
        name=name,
        install_dir=str(folder),
        exe_path=str(exe),
        launch_args=args,
    )


def _other_store(folder: Path) -> bool:
    """Steam ya da Epic üzerinden kurulan EA oyunlarında da aynı tanım dosyası
    bulunur; onlar zaten kendi mağazalarında listelendiği için atlanır."""
    parts = {part.lower() for part in folder.parts}
    return "steamapps" in parts or (folder / ".egstore").is_dir()


def scan_ea(roots: list[Path] | None = None) -> list[Game]:
    folders: dict[str, tuple[Path, str]] = {}

    def add(folder: Path, name: str = "") -> None:
        key = os.path.normcase(os.path.normpath(str(folder)))
        if key in folders or _other_store(folder) or not (folder / MANIFEST).is_file():
            return
        folders[key] = (folder, name)

    for _key, data in uninstall.entries():
        location = uninstall.text(data, "installlocation")
        if location:
            add(Path(location), uninstall.text(data, "displayname"))
    for root in default_roots() if roots is None else roots:
        try:
            children = sorted(p for p in root.iterdir() if p.is_dir())
        except OSError:
            continue
        for child in children:
            add(child)

    games: dict[str, Game] = {}
    for folder, name in folders.values():
        game = _game_from_folder(folder, name)
        if game and game.source_id not in games:
            games[game.source_id] = game
    if not games:
        log.info("EA app oyunu bulunamadı.")
    return list(games.values())
