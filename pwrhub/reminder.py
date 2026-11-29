"""Mola hatırlatıcısı: uzun oyun oturumlarında belirli aralıklarla bildirim.

Varsayılan olarak kapalıdır; Ayarlar'dan açılır.
"""

from __future__ import annotations

from pwrhub.db import Database

KEY = "break_reminder_minutes"
OPTIONS = [(0, "Kapalı"), (60, "Her 1 saatte"), (90, "Her 1,5 saatte"), (120, "Her 2 saatte"),
           (180, "Her 3 saatte")]


def interval(db: Database) -> int:
    """Hatırlatma aralığı, dakika (0 = kapalı)."""
    try:
        value = int(db.get_setting(KEY, "0"))
    except ValueError:
        return 0
    return value if value in {m for m, _label in OPTIONS} else 0


def due(elapsed_minutes: float, every: int, last_sent: int) -> int | None:
    """Gönderilmesi gereken hatırlatmanın sırası (1, 2, ...) ya da None.

    Aynı aralık için bir kez gönderilir; PwR Hub bir süre uyuyup uyansa bile
    kaçırılan hatırlatmalar üst üste gönderilmez, yalnızca sonuncusu gelir.
    """
    if every <= 0:
        return None
    step = int(elapsed_minutes // every)
    return step if step >= 1 and step > last_sent else None


def long_duration(minutes: float) -> str:
    """90 -> '1 saat 30 dakika' (bildirimlerde kısaltmasız yazım)."""
    hours, mins = divmod(int(round(minutes)), 60)
    parts = ([f"{hours} saat"] if hours else []) + ([f"{mins} dakika"] if mins else [])
    return " ".join(parts) or "1 dakika"


def message(game_name: str, elapsed_minutes: float) -> tuple[str, str]:
    return ("Mola zamanı",
            f"{long_duration(elapsed_minutes)} süredir {game_name} oynuyorsun. Kısa bir mola "
            "gözlerini, bileklerini ve sırtını dinlendirir.")
