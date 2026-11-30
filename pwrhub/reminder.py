"""Mola hatırlatıcısı: uzun oyun oturumlarında belirli aralıklarla bildirim.

Varsayılan olarak kapalıdır; Ayarlar'dan açılır.
"""

from __future__ import annotations

from pwrhub.db import Database
from pwrhub.i18n import N_, tr

KEY = "break_reminder_minutes"
OPTIONS = [(0, N_("Kapalı")), (60, N_("Her 1 saatte")), (90, N_("Her 1,5 saatte")), (120, N_("Her 2 saatte")),
           (180, N_("Her 3 saatte"))]


def interval(db: Database) -> int:
    """Hatırlatma aralığı, dakika (0 = kapalı)."""
    try:
        value = int(db.get_setting(KEY, "0"))
    except ValueError:
        return 0
    return value if value in {m for m, _label in OPTIONS} else 0


def due(elapsed_minutes: float, every: int, last_mark: float) -> float | None:
    """Hatırlatma zamanı geldiyse yeni hatırlatmanın dakika işaretini döndürür.

    `last_mark`: bu oturumda gönderilen son hatırlatmanın dakikası (yoksa 0).
    Bir sonraki hatırlatma, sonuncudan `every` dakika sonra gelir; böylece
    aralık oturum ortasında değiştirilse de doğru çalışır. Kaçırılan
    hatırlatmalar üst üste gönderilmez, yalnızca sonuncusu gelir.
    """
    if every <= 0:
        return None
    waited = elapsed_minutes - last_mark
    if waited < every:
        return None
    return last_mark + every * int(waited // every)


def long_duration(minutes: float) -> str:
    """90 -> '1 saat 30 dakika' (bildirimlerde kısaltmasız yazım)."""
    hours, mins = divmod(int(round(minutes)), 60)
    parts = (([tr("{hours} saat").format(hours=hours)] if hours else [])
             + ([tr("{minutes} dakika").format(minutes=mins)] if mins else []))
    return " ".join(parts) or tr("{minutes} dakika").format(minutes=1)


def message(game_name: str, elapsed_minutes: float) -> tuple[str, str]:
    return (tr("Mola zamanı"),
            tr('{v} süredir {game_name} oynuyorsun. Kısa bir mola gözlerini, bileklerini ve sırtını '
               'dinlendirir.').format(v=long_duration(elapsed_minutes), game_name=game_name))
