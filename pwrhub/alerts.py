"""Oyun sırasında anlık uyarılar.

Rapor oyun bittikten sonra gelir; bazı durumlar ise oyun sürerken bilinmeye
değer: ekran kartı ya da işlemci tehlikeli ölçüde ısındıysa, bellek ya da
ekran kartı belleği dolduysa. Bu durum en az `SUSTAIN` boyunca sürerse küçük
bir Windows bildirimi gösterilir. Aynı uyarı bir oturumda `COOLDOWN` içinde
yinelenmez; kısa süreli sıçramalar uyarı vermez.

Not: Windows'un "Oyun oynarken rahatsız etme" ayarı açıksa bildirim tam
ekran oyunun üstünde görünmez, bildirim merkezine düşer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from pwrhub.i18n import N_, percent, tr
from pwrhub.models import Sample
from pwrhub.report import friendly_name

KEY_ENABLED = "live_alerts"
SUSTAIN = timedelta(seconds=20)
COOLDOWN = timedelta(minutes=10)
# Eşiğin bu kadar altına inmeden durum "geçti" sayılmaz (sınırda gidip gelmesin).
HYSTERESIS = 3.0


@dataclass(frozen=True)
class Rule:
    kind: str
    field: str
    threshold: float
    title: str     # N_ ile işaretli; gösterilirken çevrilir
    advice: str


RULES = (
    Rule("gpu_temp", "gpu_temp", 90.0, N_("Ekran kartı çok ısındı: {value}°C"),
         N_("Bu sıcaklıkta ekran kartı kendini korumak için yavaşlar ve oyun takılabilir. "
            "Oyunda FPS sınırı koymak ya da grafik ayarlarını düşürmek ısıyı azaltır.")),
    Rule("cpu_temp", "cpu_temp", 95.0, N_("İşlemci çok ısındı: {value}°C"),
         N_("Bu sıcaklıkta işlemci yavaşlar ve oyun takılabilir. Soğutucu ve fanları kontrol et; "
            "dizüstüyse sert ve düz bir zeminde oyna.")),
    Rule("mem", "mem", 95.0, N_("Bellek neredeyse dolu: {value}"),
         N_("Oyun takılabilir ya da kapanabilir.")),
    Rule("vram", "gpu_mem", 98.0, N_("Ekran kartı belleği dolu: {value}"),
         N_("Dokular diske taşar ve oyun takılabilir. Doku kalitesini ya da çözünürlüğü düşürmek "
            "yardımcı olur.")),
)


@dataclass
class Alert:
    kind: str
    title: str
    text: str


def _message(rule: Rule, sample: Sample, value: float) -> Alert:
    shown = f"{round(value)}" if rule.kind.endswith("temp") else percent(value)
    text = tr(rule.advice)
    if rule.kind == "mem" and sample.top_mem_name and sample.top_mem >= sample.game_mem:
        text += " " + tr("{program} belleğin {share} kadarını kullanıyor; kapatmak yardımcı olur.").format(
            program=friendly_name(sample.top_mem_name), share=percent(sample.top_mem))
    elif rule.kind == "mem":
        text += " " + tr("Arka plandaki programları kapatmak yardımcı olur.")
    return Alert(rule.kind, tr(rule.title).format(value=shown), text)


class AlertTracker:
    """Oturum başına hangi durumun ne zamandan beri sürdüğünü izler."""

    def __init__(self) -> None:
        self._since: dict[tuple[int, str], datetime] = {}   # (oturum, tür) -> eşiği aştığı an
        self._last: dict[tuple[int, str], datetime] = {}    # (oturum, tür) -> son uyarı

    def update(self, session_id: int, sample: Sample) -> list[Alert]:
        alerts = []
        for rule in RULES:
            key = (session_id, rule.kind)
            value = getattr(sample, rule.field)
            if value is None or value < rule.threshold - HYSTERESIS:
                self._since.pop(key, None)
                continue
            if value < rule.threshold:
                continue   # sınırın biraz altında: süre sayılmaya devam eder ama başlamaz
            since = self._since.setdefault(key, sample.ts)
            last = self._last.get(key)
            if sample.ts - since >= SUSTAIN and (last is None or sample.ts - last >= COOLDOWN):
                self._last[key] = sample.ts
                alerts.append(_message(rule, sample, value))
        return alerts

    def forget(self, session_id: int) -> None:
        for store in (self._since, self._last):
            for key in [k for k in store if k[0] == session_id]:
                del store[key]
