"""Xbox uygulaması ve Microsoft Store ile kurulan oyunları bulur.

Windows, kurulu her uygulama paketini şu anahtara yazar:
    HKCU\\Software\\Classes\\Local Settings\\Software\\Microsoft\\Windows\\
        CurrentVersion\\AppModel\\Repository\\Packages\\<paket tam adı>
Değerler arasında paketin klasörü (PackageRootFolder) bulunur. Bunlardan
yalnızca klasöründe MicrosoftGame.config olanlar oyundur: Xbox PC / Game Pass
oyunlarının hepsi bu dosyayla gelir. Hesap makinesi gibi sıradan uygulamalar
listelenmez.

Oyunlar Windows'un kendi uygulama adresiyle açılır:
    shell:AppsFolder\\<paket aile adı>!<uygulama kimliği>
Böylece Xbox oturumu ve lisans denetimi oyunun beklediği gibi çalışır.
"""

from __future__ import annotations

import logging
import os
import xml.etree.ElementTree as ET
from pathlib import Path

from pwrhub import registry
from pwrhub.models import SOURCE_XBOX, Game

log = logging.getLogger(__name__)

PACKAGES_KEY = (r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
                r"\AppModel\Repository\Packages")
GAME_CONFIG = "MicrosoftGame.config"
MANIFEST = "AppxManifest.xml"


def family_name(full_name: str) -> str:
    """Paket tam adından aile adı: 'Ad_1.0.0.0_x64__yayinci' -> 'Ad_yayinci'."""
    parts = full_name.split("_")
    return f"{parts[0]}_{parts[-1]}" if len(parts) >= 2 else full_name


def _plain(text: str | None) -> str:
    """Okunur bir ad mı? ('ms-resource:...' ve '@{...}' gibi başvurular değil.)"""
    text = (text or "").strip()
    return "" if not text or text.lower().startswith(("ms-resource:", "@{")) else text


def _read_xml(path: Path) -> ET.Element | None:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None
    for element in root.iter():
        if isinstance(element.tag, str) and "}" in element.tag:
            element.tag = element.tag.split("}", 1)[1]
    return root


def _logo(root_dir: Path, visuals: ET.Element | None) -> str:
    """Oyunun mağaza logosu (varsa). Paketlerde ölçek ekli adlar da olabilir:
    'StoreLogo.png' yerine 'StoreLogo.scale-200.png'."""
    if visuals is None:
        return ""
    for attribute in ("Square480x480Logo", "Square150x150Logo", "StoreLogo"):
        value = visuals.get(attribute)
        if not value:
            continue
        candidate = root_dir.joinpath(*value.replace("\\", "/").split("/"))
        if candidate.is_file():
            return str(candidate)
        scaled = sorted(candidate.parent.glob(f"{candidate.stem}.scale-*{candidate.suffix}"))
        if scaled:
            return str(scaled[-1])
    return ""


def _game(full_name: str, data: dict) -> Game | None:
    folder = str(data.get("packagerootfolder", "") or "").strip()
    if not folder:
        return None
    root_dir = Path(folder)
    config = _read_xml(root_dir / GAME_CONFIG)
    if config is None:
        return None   # oyun değil (sıradan uygulama) ya da klasör okunamıyor
    manifest = _read_xml(root_dir / MANIFEST)
    visuals = config.find("ShellVisuals")

    app_id = ""
    if manifest is not None:
        application = manifest.find("Applications/Application")
        app_id = application.get("Id", "") if application is not None else ""
    if not app_id:
        executable = config.find("ExecutableList/Executable")
        app_id = executable.get("Id", "") if executable is not None else ""
    if not app_id:
        return None

    name = _plain(visuals.get("DefaultDisplayName") if visuals is not None else "")
    name = name or _plain(str(data.get("displayname", "")))
    if not name and manifest is not None:
        name = _plain(manifest.findtext("Properties/DisplayName"))
    if not name:
        identity = config.find("Identity")
        name = (identity.get("Name", "") if identity is not None else "") or full_name.split("_")[0]

    family = family_name(full_name)
    return Game(
        source=SOURCE_XBOX,
        source_id=family.lower(),
        name=name,
        install_dir=os.path.normpath(folder),
        launch_uri=f"shell:AppsFolder\\{family}!{app_id}",
        cover_path=_logo(root_dir, visuals),
    )


def scan_xbox() -> list[Game]:
    games: dict[str, Game] = {}
    for full_name in registry.subkeys(registry.HKCU, PACKAGES_KEY):
        data = registry.values(registry.HKCU, f"{PACKAGES_KEY}\\{full_name}")
        game = _game(full_name, data)
        # Aynı oyunun birden çok sürümü kayıtlıysa (güncelleme sırasında) biri yeter.
        if game and game.source_id not in games:
            games[game.source_id] = game
    if not games:
        log.info("Xbox / Microsoft Store oyunu bulunamadı.")
    return list(games.values())
