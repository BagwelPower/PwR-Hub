"""Yeni sürüm denetimi.

PwR Hub açıkken 6 saatte bir GitHub'a "en son sürüm hangisi" diye sorulur.
İstekle birlikte hiçbir kullanıcı verisi gönderilmez; yalnızca yanıttaki sürüm
numarası okunur. Hiçbir şey kendiliğinden indirilmez: yeni sürüm varsa
pencerenin üstünde (pencere kapalıysa bildirimle) haber verilir ve o sürümün
indirme sayfası açılır. Denetim Ayarlar'dan kapatılabilir.
"""

from __future__ import annotations

import json
import re
import urllib.request
from datetime import datetime, timedelta

from pwrhub import __version__
from pwrhub.db import Database

RELEASES_API = "https://api.github.com/repos/BagwelPower/PwR-Hub/releases/latest"
RELEASES_PAGE = "https://github.com/BagwelPower/PwR-Hub/releases/latest"

# Ayar anahtarları
KEY_ENABLED = "update_check"         # "0" kullanıcı kapattı; başka her değer açık
KEY_LAST = "update_last_check"       # son denetim zamanı (ISO)
KEY_NOTIFIED = "update_notified"     # bildirimi gösterilmiş son sürüm
CHECK_EVERY = timedelta(hours=6)


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.3' -> (1, 2, 3). Sayı olmayan ekler (ör. '-beta') yok sayılır."""
    parts = re.findall(r"\d+", text.split("-")[0])
    return tuple(int(p) for p in parts[:3]) or (0,)


def is_newer(latest: str, current: str = __version__) -> bool:
    def padded(v):
        return parse_version(v) + (0,) * (3 - len(parse_version(v)))
    return padded(latest) > padded(current)


def fetch_release(timeout: float = 6.0):
    """GitHub'daki en son sürüm ve indirilebilir dosyaları; ulaşılamazsa None."""
    from pwrhub.selfupdate import parse_release

    request = urllib.request.Request(RELEASES_API, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"PwRHub/{__version__}",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return None   # internet yok, GitHub'a ulaşılamadı ya da yanıt bozuk
    return parse_release(data)


def fetch_latest(timeout: float = 6.0) -> str | None:
    """GitHub'daki en son sürümün numarası (ör. 'v0.3.0'); ulaşılamazsa None."""
    request = urllib.request.Request(RELEASES_API, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": f"PwRHub/{__version__}",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return None   # internet yok, GitHub'a ulaşılamadı ya da yanıt bozuk
    tag = data.get("tag_name") if isinstance(data, dict) else None
    return tag if isinstance(tag, str) and tag else None


def release_page(tag: str) -> str:
    """Belirli bir sürümün indirme sayfası."""
    return f"https://github.com/BagwelPower/PwR-Hub/releases/tag/{tag}" if tag else RELEASES_PAGE


def enabled(db: Database) -> bool:
    """Denetim açık mı? Varsayılan açıktır; yalnızca kullanıcı kapattıysa kapalı."""
    return db.get_setting(KEY_ENABLED) != "0"


def set_enabled(db: Database, value: bool) -> None:
    db.set_setting(KEY_ENABLED, "1" if value else "0")


def should_notify(db: Database, tag: str) -> bool:
    """Bu sürüm için sistem bildirimi daha önce gösterilmediyse True (ve not eder)."""
    if db.get_setting(KEY_NOTIFIED) == tag:
        return False
    db.set_setting(KEY_NOTIFIED, tag)
    return True


def is_due(db: Database, now: datetime | None = None) -> bool:
    """Denetim açık ve son denetimin üzerinden yeterince zaman geçti mi?"""
    if not enabled(db):
        return False
    last = db.get_setting(KEY_LAST)
    if not last:
        return True
    try:
        return (now or datetime.now()) - datetime.fromisoformat(last) >= CHECK_EVERY
    except ValueError:
        return True


def mark_checked(db: Database, now: datetime | None = None) -> None:
    db.set_setting(KEY_LAST, (now or datetime.now()).isoformat(timespec="seconds"))
