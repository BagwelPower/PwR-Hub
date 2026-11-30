"""Oyun başlatma.

Steam ve Epic oyunları kendi başlatıcılarının adresiyle (steam://,
com.epicgames.launcher://) açılır; böylece bulut kaydı ve DRM sorunsuz çalışır.
Elle eklenen oyunlar doğrudan .exe dosyasından çalıştırılır.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from pwrhub.cmdline import build_args
from pwrhub.i18n import tr
from pwrhub.models import Game


class LaunchError(Exception):
    """Oyun başlatılamadığında, kullanıcıya gösterilecek mesajla fırlatılır."""


class LaunchCancelled(Exception):
    """Kullanıcı Windows'un yönetici izni penceresinde "Hayır" dedi; oyun
    başlatılmadı ama bu bir hata değildir (mesaj gösterilmez)."""


def _open_uri(uri: str) -> None:
    """Adresi işletim sisteminin varsayılan uygulamasıyla açar."""
    if sys.platform == "win32":
        os.startfile(uri)  # noqa: S606 - yalnızca yerel başlatıcı adresleri
    else:
        # Windows dışı sistemler yalnızca geliştirme içindir.
        subprocess.Popen(["xdg-open", uri])


# Kullanıcı Windows'un yönetici izni penceresinde "Hayır" dedi.
_ERROR_CANCELLED = 1223


def _start_elevated(exe: Path, verb: str, args: str, cwd: str) -> None:
    """Kabuk üzerinden başlatır (gerekirse Windows izin sorar). Kullanıcı izni
    reddederse sessizce vazgeçilir; başka hatalar anlaşılır mesaja çevrilir."""
    try:
        os.startfile(str(exe), verb, args, cwd)  # noqa: S606
    except OSError as exc:
        if getattr(exc, "winerror", None) == _ERROR_CANCELLED:
            raise LaunchCancelled() from exc
        raise LaunchError(tr('Oyun yönetici olarak başlatılamadı:\n{exc}').format(exc=exc)) from exc


def _run_exe(exe: Path, args: str = "", as_admin: bool = False,
             working_dir: str = "") -> subprocess.Popen | None:
    """Exe'yi çalıştırır. Çalışma klasörü verilmemişse exe'nin kendi klasörü
    kullanılır (oyunlar dosyalarını genelde oradan arar)."""
    if not exe.is_file():
        raise LaunchError(tr('Oyun dosyası bulunamadı:\n{exe}').format(exe=exe))
    cwd = working_dir if working_dir and Path(working_dir).is_dir() else str(exe.parent)
    if as_admin and sys.platform == "win32":
        # Windows'un yönetici izni penceresi (UAC) gösterilir.
        _start_elevated(exe, "runas", args, cwd)
        return None
    try:
        return subprocess.Popen(build_args(str(exe), args), cwd=cwd)
    except OSError as exc:
        # WinError 740: oyun yönetici izni istiyor. Windows'un kendi izin
        # penceresini (UAC) göstermesi için kabuk üzerinden açıyoruz.
        if sys.platform == "win32" and getattr(exc, "winerror", None) == 740:
            _start_elevated(exe, "open", args, cwd)
            return None
        raise LaunchError(tr('Oyun başlatılamadı:\n{exc}').format(exc=exc)) from exc


def _launch_battlenet(uri: str) -> bool:
    """Battle.net oyununu uygulamanın kendi "başlat" komutuyla açar. Adres
    (battlenet://Pro) yalnızca oyunun sayfasını açtığından bu yol tercih edilir.
    Battle.net bulunamazsa False döner ve adres denenir."""
    from pwrhub.scanners.battlenet import battlenet_exe

    code = uri.split("://", 1)[1].strip("/")
    exe = battlenet_exe() if sys.platform == "win32" else ""
    if not exe or not code:
        return False
    try:
        subprocess.Popen(f'"{exe}" --exec="launch {code}"', cwd=str(Path(exe).parent))
    except OSError:
        return False
    return True


def _launch_riot(uri: str) -> None:
    """Riot oyununu Riot Client'ın "başlat" komutuyla açar."""
    from pwrhub.scanners.riot import launch_command

    command = launch_command(uri)
    if command is None:
        raise LaunchError(tr("Riot Client bulunamadı. Oyunu Riot Client'tan bir kez açmayı dene."))
    exe, args = command
    _run_exe(Path(exe), args)


def launch(game: Game) -> subprocess.Popen | None:
    """Oyunu başlatır.

    Doğrudan çalıştırılan oyunlarda süreç nesnesi döner (2. aşamadaki oturum
    takibi bunu kullanacak); başlatıcı adresiyle açılanlarda None döner.
    """
    if game.launch_uri.lower().startswith("battlenet://") and _launch_battlenet(game.launch_uri):
        return None
    if game.launch_uri.startswith("riotclient:"):
        _launch_riot(game.launch_uri)
        return None
    if game.launch_uri:
        try:
            _open_uri(game.launch_uri)
            return None
        except OSError as exc:
            # Başlatıcı kurulu değilse exe yolu varsa onu dene. Mağaza oyununda
            # kullanıcının elle girdiği ayarlar geçerli değildir; yalnızca
            # mağazanın kaydındaki bağımsız değişkenler kullanılır.
            if not game.exe_path:
                raise LaunchError(
                    tr('{source_label} başlatıcısı açılamadı:\n{exc}').format(
                            source_label=game.source_label, exc=exc)
                ) from exc
            return _run_exe(Path(game.exe_path), game.launch_args, False, game.working_dir)
    if game.exe_path:
        return _run_exe(Path(game.exe_path), game.effective_args, game.run_as_admin, game.working_dir)
    raise LaunchError(tr("Bu oyun için başlatma bilgisi yok."))


def open_install_dir(game: Game) -> None:
    """Oyunun kurulu olduğu klasörü dosya gezgininde açar."""
    if not game.install_dir or not Path(game.install_dir).is_dir():
        raise LaunchError(tr("Oyun klasörü bulunamadı."))
    _open_uri(game.install_dir)
