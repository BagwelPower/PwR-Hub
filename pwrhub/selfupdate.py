"""Tek tıkla güncelleme: yeni sürümü GitHub'dan indirir ve kurar.

İki dağıtım biçimi vardır:
  - Kurulan sürüm (kurulum sihirbazıyla, klasörde unins000.exe bulunur):
    yeni kurulum dosyası indirilir; PwR Hub kapanınca sessizce çalıştırılır ve
    bitince PwR Hub yeniden açılır. Kütüphane ve ayarlar korunur.
  - Taşınabilir PwRHub.exe: yeni dosya indirilir, eski dosyanın adı
    "PwRHub.exe.old" yapılıp yenisi yerine konur (Windows çalışan bir dosyanın
    adının değiştirilmesine izin verir), PwR Hub kapanınca yenisi açılır.
    Eski dosya yeni sürümün ilk açılışında silinir.

Güvenlik: yalnızca bu projenin GitHub yayın sayfasındaki dosyalar indirilir;
dosyanın boyutu ve (GitHub bildiriyorsa) SHA-256 özeti denetlenir. Kurulum
kullanıcı "Güncelle"ye bastığında yapılır, asla kendiliğinden değil.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from pwrhub import __version__
from pwrhub.i18n import tr

log = logging.getLogger(__name__)

DOWNLOAD_PREFIX = "https://github.com/BagwelPower/PwR-Hub/releases/download/"
INSTALLED, PORTABLE = "installed", "portable"
OLD_SUFFIX = ".old"
_CHUNK = 256 * 1024


class UpdateError(Exception):
    """Güncelleme yapılamadı; mesaj kullanıcıya gösterilir."""


class UpdateCancelled(Exception):
    """Kullanıcı indirmeyi durdurdu."""


@dataclass
class Asset:
    name: str
    url: str
    size: int
    sha256: str = ""     # GitHub bildirmiyorsa boş


@dataclass
class Release:
    tag: str
    installer: Asset | None = None
    portable: Asset | None = None


def parse_release(data: object) -> Release | None:
    """GitHub'ın "en son sürüm" yanıtından sürüm ve indirilebilir dosyalar."""
    if not isinstance(data, dict) or not isinstance(data.get("tag_name"), str) or not data["tag_name"]:
        return None
    release = Release(tag=data["tag_name"])
    for item in data.get("assets") or []:
        if not isinstance(item, dict):
            continue
        name, url = str(item.get("name", "")), str(item.get("browser_download_url", ""))
        if not url.startswith(DOWNLOAD_PREFIX):
            continue   # başka bir yerden dosya indirilmez
        digest = str(item.get("digest") or "")
        asset = Asset(name, url, int(item.get("size") or 0),
                      digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else "")
        lower = name.lower()
        if lower.startswith("pwrhub-kurulum-") and lower.endswith(".exe"):
            release.installer = asset
        elif lower == "pwrhub.exe":
            release.portable = asset
    return release


def install_kind(executable: str | None = None) -> str:
    """Bu kopya nasıl dağıtıldı? "installed", "portable" ya da "" (kaynak koddan
    çalışıyor; kendini güncelleyemez)."""
    if executable is None:
        if not getattr(sys, "frozen", False) or sys.platform != "win32":
            return ""
        executable = sys.executable
    exe = Path(executable)
    return INSTALLED if (exe.parent / "unins000.exe").is_file() else PORTABLE


def asset_for(release: Release, kind: str) -> Asset | None:
    return release.installer if kind == INSTALLED else release.portable if kind == PORTABLE else None


def download(asset: Asset, target_dir: Path, progress: Callable[[int], None] | None = None,
             cancelled: Callable[[], bool] | None = None, timeout: float = 30.0) -> Path:
    """Dosyayı indirir ve denetler; indirilen dosyanın yolunu döndürür."""
    if not asset.url.startswith(DOWNLOAD_PREFIX):
        raise UpdateError(tr("Güncelleme dosyasının adresi geçersiz."))
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / asset.name
    partial = target.with_name(target.name + ".part")
    request = urllib.request.Request(asset.url, headers={"User-Agent": f"PwRHub/{__version__}"})
    digest, received = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, open(partial, "wb") as handle:
            while True:
                if cancelled and cancelled():
                    raise UpdateCancelled()
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                handle.write(chunk)
                digest.update(chunk)
                received += len(chunk)
                if progress and asset.size:
                    progress(min(int(received * 100 / asset.size), 100))
    except UpdateCancelled:
        partial.unlink(missing_ok=True)
        raise
    except OSError as exc:
        partial.unlink(missing_ok=True)
        raise UpdateError(tr("Güncelleme indirilemedi: {exc}").format(exc=exc)) from exc
    if asset.size and received != asset.size:
        partial.unlink(missing_ok=True)
        raise UpdateError(tr("İndirilen dosya eksik geldi. Bağlantını denetleyip yeniden dene."))
    if asset.sha256 and digest.hexdigest() != asset.sha256:
        partial.unlink(missing_ok=True)
        raise UpdateError(tr("İndirilen dosya doğrulanamadı (özet uyuşmuyor); kurulmadı."))
    os.replace(partial, target)
    return target


def download_dir() -> Path:
    return Path(tempfile.gettempdir()) / "PwRHub-guncelleme"


# Yeni süreç PwR Hub'dan bağımsız başlasın (PwR Hub kapanınca o da kapanmasın).
_DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
_BREAKAWAY = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000) if sys.platform == "win32" else 0


def clean_environment() -> dict[str, str]:
    """Yeni sürece verilecek ortam değişkenleri.

    Paketlenmiş PwR Hub, PyInstaller'ın kendi değişkenleriyle çalışır (açıldığı
    geçici klasörün yeri vb.). Bunlar yeni sürece geçerse yeni .exe kendi
    dosyalarını açmak yerine ESKİ sürümün geçici klasörünü kullanır: güncelleme
    sonrası eski kod çalışır ve eski sürecin başlatıcısı kapanamaz. Bu yüzden
    temizlenir ve PyInstaller'a "bağımsız yeni bir kopya" olduğu söylenir.
    """
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _start(args: list[str]) -> None:
    """Programı doğrudan başlatır. (Gizli PowerShell kullanılmaz: virüs
    programları "indirilen dosyayı çalıştıran gizli PowerShell"i engelleyebiliyor.)"""
    log.info("Güncelleme adımı başlatılıyor: %s", args)
    # Tek dosyalık .exe iki süreçle çalışır; başlatıcı süreç, çocuklarının
    # hepsi kapanana kadar bekleyebilir. Yeni süreç ondan ayrılsın ki eski
    # sürüm tamamen kapanabilsin. Windows izin vermezse ayrılmadan başlatılır.
    last_error: OSError | None = None
    for flags in (_DETACHED | _BREAKAWAY, _DETACHED):
        try:
            # Penceresiz uygulamada standart giriş/çıkış yoktur; açıkça boş
            # verilmezse Windows "geçersiz tutamaç" hatası verebilir.
            subprocess.Popen(args, creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=clean_environment())
            return
        except OSError as exc:
            last_error = exc
    raise UpdateError(tr("Güncelleme başlatılamadı: {exc}").format(exc=last_error)) from last_error


def install_after_exit(installer: Path) -> None:
    """Kurulum dosyasını sessiz güncelleme kipinde hemen başlatır. Kurulum,
    PwR Hub kapanana kadar bekler (installer/pwrhub.iss), kurar ve PwR Hub'ı
    yeniden açar. Çağıran taraf ardından PwR Hub'ı kapatmalıdır."""
    _start([str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/PWRHUBUPDATE=1"])


def _rename_with_retry(source: Path, target: Path, attempts: int, delay: float) -> None:
    """Virüs programı yeni dosyayı tararken kısa süre kilitleyebilir; birkaç kez dener."""
    for attempt in range(attempts):
        try:
            source.rename(target)
            return
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(delay)


def replace_portable(new_exe: Path, current: Path, attempts: int = 10, delay: float = 0.5) -> None:
    """Taşınabilir dosyayı yenisiyle değiştirir. Hata olursa eski dosya yerinde kalır."""
    old = current.with_name(current.name + OLD_SUFFIX)
    try:
        old.unlink(missing_ok=True)
        _rename_with_retry(current, old, attempts, delay)
    except OSError as exc:
        raise UpdateError(tr("PwR Hub'ın bulunduğu klasöre yazılamıyor; yeni sürümü indirme "
                             "sayfasından elle indirebilirsin.\n{exc}").format(exc=exc)) from exc
    try:
        shutil.move(str(new_exe), str(current))
    except OSError as exc:
        old.rename(current)
        raise UpdateError(tr("Yeni dosya yerine konamadı: {exc}").format(exc=exc)) from exc


def restart_after_exit(exe: Path) -> None:
    """Yeni dosyayı başlatır; o da bu süreç kapanana kadar bekleyip açılır."""
    _start([str(exe), "--after-update", str(os.getpid())])


def swap_after_exit(new_exe: Path, current: Path) -> None:
    """Dosya şu an değiştirilemiyorsa (kilitli): indirilen yeni dosya başlatılır;
    PwR Hub kapanınca kendini eskisinin yerine kopyalar ve oradan açılır
    (app.py: --finish-update)."""
    _start([str(new_exe), "--finish-update", str(current), "--after-update", str(os.getpid())])


def wait_for_exit(pid: int, timeout: float = 30.0) -> None:
    """Güncellemeden sonra: eski PwR Hub süreci kapanana kadar bekler."""
    import psutil

    try:
        psutil.Process(pid).wait(timeout=timeout)
    except (psutil.NoSuchProcess, psutil.TimeoutExpired, psutil.AccessDenied):
        pass


def finish_portable(target: Path, attempts: int = 30, delay: float = 1.0) -> bool:
    """Geçici klasörden çalışan yeni dosya kendini eskisinin yerine kopyalar.
    Başarırsa oradan açar ve True döner."""
    source = Path(sys.executable)
    for attempt in range(attempts):
        try:
            shutil.copy2(source, target)
            break
        except OSError:
            if attempt == attempts - 1:
                log.exception("Yeni sürüm yerine konamadı: %s", target)
                return False
            time.sleep(delay)
    _start([str(target)])
    return True


def cleanup_old(executable: str | None = None) -> None:
    """Önceki güncellemeden kalan eski dosyayı ve indirilenleri siler."""
    if executable is None:
        if not getattr(sys, "frozen", False):
            return
        executable = sys.executable
    old = Path(executable).with_name(Path(executable).name + OLD_SUFFIX)
    for path in (old,):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.debug("Eski dosya silinemedi: %s", path)
    shutil.rmtree(download_dir(), ignore_errors=True)


def apply(downloaded: Path, kind: str) -> None:
    """İndirilen güncellemeyi uygular. Ardından PwR Hub kapanmalıdır."""
    if kind == INSTALLED:
        install_after_exit(downloaded)
    elif kind == PORTABLE:
        current = Path(sys.executable)
        log.info("Taşınabilir güncelleme: %s -> %s", downloaded, current)
        try:
            replace_portable(downloaded, current)
        except UpdateError:
            if not os.access(current.parent, os.W_OK):
                raise   # klasöre gerçekten yazılamıyor: kullanıcıya söylenir
            log.warning("Dosya şimdi değiştirilemedi; PwR Hub kapanınca değiştirilecek", exc_info=True)
            swap_after_exit(downloaded, current)
            return
        restart_after_exit(current)
    else:
        raise UpdateError(tr("Bu kopya kendini güncelleyemiyor."))
