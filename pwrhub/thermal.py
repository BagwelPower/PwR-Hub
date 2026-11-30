"""İşlemci sıcaklığı (DENEYSEL, yalnızca Windows, yalnızca okuma).

Windows'un yönetici izni gerektirmeyen "Thermal Zone Information" performans
sayaçları okunur. Bu, anakartın ACPI üzerinden bildirdiği ısı bölgesidir:
birçok bilgisayarda işlemci paketine yakın bir değer verir, bazılarında ise
hiç değişmeyen sahte bir değer (ör. 27,8 °C) ya da hiçbir şey bildirmez.

Bu yüzden:
  - anlamsız değerler (20 °C altı, 115 °C üstü) elenir,
  - uzun süre hiç değişmeyen bir değer "güvenilmez" sayılır ve gösterilmez,
  - okunamazsa ölçüm sessizce kapanır.

Tam doğru işlemci sıcaklığı çekirdek düzeyinde bir sürücü gerektirir; virüs
programları bunu genelde zararlı sayar ve yönetici izni ister. PwR Hub bilerek
bu yolu kullanmaz.
"""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)

_ZONE_PRECISE = r"\Thermal Zone Information(*)\High Precision Temperature"   # Kelvin x 10
_ZONE = r"\Thermal Zone Information(*)\Temperature"                          # Kelvin

MIN_C, MAX_C = 20.0, 115.0
# Düşük bir değer bu kadar ardışık okumada hiç değişmezse sahte sayılır (3 sn'lik
# ölçümlerde yaklaşık 3 dakika). Sahte değerler genelde oda sıcaklığına yakındır
# (ör. 27,8 °C); yük altında sabit duran gerçek bir 70 °C sahte sayılmaz.
STUCK_READS = 60
FAKE_BELOW_C = 35.0


def zone_celsius(precise: list[tuple[str, float]], plain: list[tuple[str, float]]) -> float | None:
    """Sayaç değerlerinden en sıcak anlamlı bölgenin sıcaklığı (°C)."""
    values = [v / 10 - 273.15 for _name, v in precise if v > 0]
    if not values:
        values = [v - 273.15 for _name, v in plain if v > 0]
    sensible = [round(c, 1) for c in values if MIN_C <= c <= MAX_C]
    return max(sensible) if sensible else None


class CpuTempReader:
    """`read()` her çağrıda °C ya da (ölçülemiyorsa / güvenilmezse) None döndürür."""

    def __init__(self, source=None) -> None:
        # `source`: (precise, plain) listelerini döndüren işlev; testlerde verilir.
        self._source = source
        self._last: float | None = None
        self._same = 0
        self._stuck = False
        if source is None and sys.platform == "win32":
            try:
                from pwrhub.gpu import _PdhQuery

                query = _PdhQuery([_ZONE_PRECISE, _ZONE])
                self._source = lambda: (lambda d: (d.get(_ZONE_PRECISE, []), d.get(_ZONE, [])))(query.read())
            except Exception:
                log.info("İşlemci sıcaklığı okunamıyor: bu bilgisayar Thermal Zone sayacı bildirmiyor.")

    @property
    def available(self) -> bool:
        """Sıcaklık şu an gösterilebiliyor mu? (okunamıyorsa ya da sabit/sahteyse False)"""
        return self._source is not None and not self._stuck

    def read(self) -> float | None:
        # Sabit (sahte) değerde de okumaya devam edilir; değer değişirse geri gelir.
        if self._source is None:
            return None
        try:
            value = zone_celsius(*self._source())
        except Exception as exc:
            log.info("İşlemci sıcaklığı ölçümü durduruldu: %s", exc)
            self._source = None
            return None
        if value is None:
            return None
        self._same = self._same + 1 if value == self._last else 0
        self._last = value
        if self._same >= STUCK_READS and value < FAKE_BELOW_C:
            if not self._stuck:
                log.info("İşlemci sıcaklığı hiç değişmiyor (%.1f °C); değişene kadar gösterilmeyecek.", value)
            self._stuck = True
            return None
        self._stuck = False   # değer değişti: gerçek bir ölçüm, yeniden göster
        return value
