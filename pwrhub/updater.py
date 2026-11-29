"""Yeni sürüm denetimi (isteğe bağlı).

Kullanıcı izin verirse günde en fazla bir kez GitHub'a "en son sürüm hangisi"
diye sorulur. İstekle birlikte hiçbir kullanıcı verisi gönderilmez; yalnızca
yanıttaki sürüm numarası okunur. Hiçbir şey kendiliğinden indirilmez:
yeni sürüm varsa kullanıcıya indirme sayfası gösterilir.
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
KEY_ENABLED = "update_check"         # "1" açık, "0" kapalı, "" henüz sorulmadı
KEY_LAST = "update_last_check"       # son denetim zamanı (ISO)
CHECK_EVERY = timedelta(hours=20)


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.2.3' -> (1, 2, 3). Sayı olmayan ekler (ör. '-beta') yok sayılır."""
    parts = re.findall(r"\d+", text.split("-")[0])
    return tuple(int(p) for p in parts[:3]) or (0,)


def is_newer(latest: str, current: str = __version__) -> bool:
    def padded(v):
        return parse_version(v) + (0,) * (3 - len(parse_version(v)))
    return padded(latest) > padded(current)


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


def consent(db: Database) -> str:
    """'1' (izin verildi), '0' (reddedildi) ya da '' (henüz sorulmadı)."""
    return db.get_setting(KEY_ENABLED)


def is_due(db: Database, now: datetime | None = None) -> bool:
    """Denetim açık ve son denetimin üzerinden yeterince zaman geçti mi?"""
    if consent(db) != "1":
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
