"""Takılma dedektifi: performans örneklerinden sade dilde rapor üretir.

Ölçülen kaynaklar:
  cpu   toplam işlemci kullanımı (bütün çekirdeklerin ortalaması)
  core  en yoğun tek işlemci çekirdeği
  mem   bellek
  disk  disk meşguliyeti
  gpu   ekran kartı kullanımı (ölçülebildiyse)
  vram  ekran kartı belleği doluluğu (ölçülebildiyse)
  temp  ekran kartı sıcaklığı, °C (ölçülebildiyse)
  ctemp işlemci sıcaklığı, °C (ölçülebildiyse)

FPS ölçülebildiyse rapora ayrıca ortalama FPS, %1 düşük FPS, takılma karesi
sayısı ve en sert FPS düşüşünün sebebi eklenir. FPS zorlanma notunu
değiştirmez: not bilgisayarın ne kadar zorlandığını anlatır, FPS ise oyunun
nasıl aktığını.

Zorlanma notu nasıl hesaplanır?
  1. Her ölçümde her kaynak için bir "zorlanma" hesaplanır: kaynak rahat
     eşiğinin altındaysa 0, %100'e dayandıysa o kaynağın üst sınırı.
  2. İşlemci, bellek ve diskin üst sınırı 100'dür: bunlar tıkanınca oyun
     doğrudan takılır. Tek çekirdek (60) ve ekran kartı kullanımının (50) üst
     sınırı daha düşüktür, çünkü FPS sınırı olmayan oyunlarda bunların sınırda
     çalışması olağandır ve tek başına takılma anlamına gelmez. VRAM (80)
     dolunca dokular diske taşar; sıcaklık (60) 83°C'den sonra sayılır, çünkü
     ekran kartları ısınınca kendini korumak için yavaşlar.
  3. O anın zorlanması, kaynaklardan en kötüsüdür.
  4. Oturum notu = 0,6 x (en kötü %5'lik dilimin sınırı) + 0,4 x (ortalama).
     Böylece hem kısa süreli sert tıkanmalar hem de uzun süren hafif
     zorlanmalar nota yansır.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from pwrhub.i18n import N_, percent, tr
from pwrhub.models import Sample

RESOURCES = ("cpu", "core", "mem", "disk", "gpu", "vram", "temp", "ctemp")
# Her bilgisayarda ölçülemeyebilen kaynaklar.
OPTIONAL = ("gpu", "vram", "temp", "ctemp")
# Sıcaklık olan kaynaklar (yüzde değil °C)
TEMPERATURES = ("temp", "ctemp")

# Bir kaynağın "zorlanmaya" başladığı eşikler (yüzde; sıcaklıkta °C).
THRESHOLDS = {"cpu": 70.0, "core": 85.0, "mem": 80.0, "disk": 80.0, "gpu": 90.0,
              "vram": 90.0, "temp": 83.0, "ctemp": 90.0}
# Zorlanmanın en yükseğe ulaştığı değer.
LIMITS = {"cpu": 100.0, "core": 100.0, "mem": 100.0, "disk": 100.0, "gpu": 100.0,
          "vram": 100.0, "temp": 95.0, "ctemp": 100.0}
# Kaynağın nota en fazla ne kadar katkı yapabileceği.
STRAIN_CAP = {"cpu": 100.0, "core": 60.0, "mem": 100.0, "disk": 100.0, "gpu": 50.0,
              "vram": 80.0, "temp": 60.0, "ctemp": 60.0}

# Kaynağın ölçümdeki alan adı.
_FIELD = {"cpu": "cpu", "core": "cpu_core", "mem": "mem", "disk": "disk",
          "gpu": "gpu", "vram": "gpu_mem", "temp": "gpu_temp", "ctemp": "cpu_temp"}

RESOURCE_NAMES = {
    "cpu": N_("işlemci"),
    "core": N_("tek bir işlemci çekirdeği"),
    "mem": N_("bellek"),
    "disk": N_("disk"),
    "gpu": N_("ekran kartı"),
    "vram": N_("ekran kartı belleği (VRAM)"),
    "temp": N_("ekran kartı sıcaklığı"),
    "ctemp": N_("işlemci sıcaklığı"),
}
# "...nin %48 kadarını" kalıbı için
_RESOURCE_OF = {"cpu": N_("işlemcinin"), "core": N_("işlemcinin"), "mem": N_("belleğin"),
                "gpu": N_("ekran kartının")}
# Kaynağın oyun / diğer program payının okunduğu alanlar (çekirdek için işlemci payı kullanılır).
_SHARE_FIELD = {"cpu": "cpu", "core": "cpu", "mem": "mem", "disk": "disk", "gpu": "gpu"}

# Sık görülen programların anlaşılır adları.
_FRIENDLY = {
    "chrome.exe": N_("Chrome (tarayıcı)"),
    "msedge.exe": N_("Edge (tarayıcı)"),
    "firefox.exe": N_("Firefox (tarayıcı)"),
    "opera.exe": N_("Opera (tarayıcı)"),
    "brave.exe": N_("Brave (tarayıcı)"),
    "discord.exe": "Discord",
    "spotify.exe": "Spotify",
    "obs64.exe": N_("OBS (yayın/kayıt)"),
    "steam.exe": "Steam",
    "steamwebhelper.exe": "Steam",
    "epicgameslauncher.exe": N_("Epic Games Launcher"),
    "msmpeng.exe": N_("Windows Defender (virüs taraması)"),
    "searchindexer.exe": N_("Windows Arama dizinleyicisi"),
    "tiworker.exe": N_("Windows Update"),
    "onedrive.exe": "OneDrive",
    "teams.exe": N_("Microsoft Teams"),
    "explorer.exe": N_("Windows Gezgini"),
    "dwm.exe": N_("Windows masaüstü"),
}

# Not aralıkları: (üst sınır, etiket, düzey). Düzey arayüzde rengi belirler.
_LEVELS = [
    (25, N_("Rahat"), "good"),
    (50, N_("Hafif zorlandı"), "warning"),
    (75, N_("Zorlandı"), "serious"),
    (101, N_("Çok zorlandı"), "critical"),
]


def friendly_name(process_name: str) -> str:
    """'chrome.exe' -> 'Chrome (tarayıcı)'; bilinmeyenlerde uzantısız ad."""
    if not process_name:
        return ""
    known = _FRIENDLY.get(process_name.lower())
    if known:
        return tr(known)
    return process_name[:-4] if process_name.lower().endswith(".exe") else process_name


def value_of(sample: Sample, resource: str) -> float:
    """Ölçümdeki kaynağın değeri (yüzde; sıcaklıkta °C). Ölçülemediyse 0."""
    return getattr(sample, _FIELD[resource]) or 0.0


def measured(sample: Sample, resource: str) -> bool:
    """Bu ölçümde kaynak okunabildi mi?"""
    return getattr(sample, _FIELD[resource]) is not None


def format_value(resource: str, value: float) -> str:
    """Değeri birimiyle yazar: '%95' ya da '87°C'."""
    return f"{round(value)}°C" if resource in TEMPERATURES else percent(value)


def strain(resource: str, value: float) -> float:
    """Tek bir kaynağın zorlanması (0 ile o kaynağın üst sınırı arasında)."""
    low, high = THRESHOLDS[resource], LIMITS[resource]
    return max(0.0, min((value - low) / (high - low), 1.0)) * STRAIN_CAP[resource]


def sample_strain(sample: Sample) -> tuple[float, str]:
    """Bir ölçümün zorlanması ve buna sebep olan kaynak."""
    worst = max(RESOURCES, key=lambda r: (strain(r, value_of(sample, r)), -RESOURCES.index(r)))
    return strain(worst, value_of(sample, worst)), worst


def score_level(score: int) -> tuple[str, str]:
    """Nota karşılık gelen (etiket, düzey)."""
    for limit, label, level in _LEVELS:
        if score < limit:
            return tr(label), level
    return tr(_LEVELS[-1][1]), _LEVELS[-1][2]


@dataclass
class WorstMoment:
    """Bilgisayarın en çok zorlandığı an."""

    ts: datetime
    resource: str            # RESOURCES içinden biri
    value: float             # o kaynağın o andaki kullanımı, %
    culprit: str             # o kaynağı en çok tüketen program (okunur ad)
    culprit_amount: float    # payı: yüzde; diskte MB/sn
    culprit_is_game: bool
    total_cpu: float = 0.0   # o andaki toplam işlemci kullanımı (çekirdek yorumu için)


@dataclass
class FpsSummary:
    average: float           # oturumun ortalama FPS'i
    low: float               # %1 düşük FPS ortalaması
    spikes: int              # gözle görülür takılma karesi sayısı
    worst_ts: datetime | None = None   # en sert düşüşün anı
    worst_low: float = 0.0
    worst_resource: str = ""           # o an zorlanan kaynak (yoksa boş)


@dataclass
class Report:
    score: int
    label: str
    level: str                               # good / warning / serious / critical
    average: dict[str, float]
    peak: dict[str, float]
    game_average: dict[str, float]           # oyunun kendi ortalama payı (cpu, mem, gpu)
    over_threshold: dict[str, float]         # oturumun yüzde kaçında eşik aşıldı
    worst: WorstMoment | None
    available: set[str] = field(default_factory=set)   # ölçülebilen isteğe bağlı kaynaklar
    lines: list[str] = field(default_factory=list)     # sade dilde yorumlar
    fps: FpsSummary | None = None

    @property
    def has_gpu(self) -> bool:
        return "gpu" in self.available


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(int(len(ordered) * fraction), len(ordered) - 1)]


def _find_worst(samples: list[Sample], game_name: str) -> WorstMoment | None:
    best, best_key = None, (0.0, 0.0)
    for sample in samples:
        level, resource = sample_strain(sample)
        key = (level, value_of(sample, resource))
        if level > 0 and key > best_key:
            best, best_key = (sample, resource), key
    if best is None:
        return None

    sample, resource = best
    if resource in TEMPERATURES:
        # Sıcaklığın tek bir "sorumlu programı" yoktur.
        return WorstMoment(sample.ts, resource, value_of(sample, resource), game_name, 0.0, True, sample.cpu)
    if resource == "vram":
        # VRAM için yalnızca oyunun payı bilinir.
        value = sample.gpu_mem or 0.0
        if sample.game_gpu_mem >= value / 2:
            return WorstMoment(sample.ts, resource, value, game_name, sample.game_gpu_mem, True, sample.cpu)
        return WorstMoment(sample.ts, resource, value, tr("diğer programlar"),
                           value - sample.game_gpu_mem, False, sample.cpu)
    share = _SHARE_FIELD[resource]
    game_amount = getattr(sample, f"game_{share}")
    other_amount = getattr(sample, f"top_{share}")
    other_name = getattr(sample, f"top_{share}_name")
    if game_amount >= other_amount or not other_name:
        culprit, amount, is_game = game_name, game_amount, True
    else:
        culprit, amount, is_game = friendly_name(other_name), other_amount, False
    return WorstMoment(sample.ts, resource, value_of(sample, resource),
                       culprit, amount, is_game, sample.cpu)


def _pct(value: float) -> str:
    return percent(value)


def _headline(worst: WorstMoment) -> str:
    """En zor anı anlatan cümle."""
    who = tr("oyunun kendisi") if worst.culprit_is_game else worst.culprit
    when = tr('Saat {ts:%H:%M} civarında').format(ts=worst.ts)
    if worst.resource == "core":
        return (
            tr('{when} işlemcinin bir çekirdeği {v} seviyesine çıktı (toplam işlemci kullanımı yalnızca '
               '{v2} iken). Bu, işin tek çekirdeğe yığıldığını gösterir; o sırada işlemciyi en çok {who} '
               'kullanıyordu.').format(when=when, v=_pct(worst.value), v2=_pct(worst.total_cpu), who=who)
        )
    if worst.resource == "temp":
        return (tr('{when} ekran kartı {v}°C sıcaklığa ulaştı. Bu sıcaklıkta ekran kartları kendini korumak '
                   'için yavaşlar ve oyun takılabilir.').format(when=when, v=round(worst.value)))
    if worst.resource == "ctemp":
        return (tr('{when} işlemci {v}°C sıcaklığa ulaştı. Bu sıcaklıkta işlemciler kendini korumak için '
                   'yavaşlar ve oyun takılabilir.').format(when=when, v=round(worst.value)))
    if worst.resource == "vram":
        return (tr("{when} ekran kartı belleği (VRAM) {v} doldu; o sırada {who} VRAM'in {v2} kadarını "
                   'kullanıyordu.').format(
                           when=when, v=_pct(worst.value), who=who, v2=_pct(worst.culprit_amount)))
    name = tr(RESOURCE_NAMES[worst.resource])
    if worst.resource == "disk":
        share = tr('saniyede {culprit_amount:.0f} MB okuyup yazıyordu').format(
                culprit_amount=worst.culprit_amount)
    else:
        share = (tr('{v} {v2} kadarını tek başına kullanıyordu').format(
                v=tr(_RESOURCE_OF[worst.resource]), v2=_pct(worst.culprit_amount)))
    return tr('{when} {name} {v} seviyesine çıktı; o sırada {who} {share}.').format(
            when=when, name=name, v=_pct(worst.value), who=who, share=share)


def _advice(worst: WorstMoment) -> str:
    """En zor ana göre tek cümlelik öneri."""
    if worst.resource == "temp":
        return (tr("Kasanın hava akışını ve fanlardaki tozu kontrol et. Oyunda FPS sınırı "
                "koymak ekran kartını daha serin tutar."))
    if worst.resource == "ctemp":
        return (tr("İşlemci soğutucusundaki tozu ve fanların çalıştığını kontrol et; dizüstüyse sert "
                "ve düz bir zeminde oyna. Sorun sürerse termal macunun yenilenmesi gerekebilir."))
    if worst.resource == "vram":
        if worst.culprit_is_game:
            return (tr("Ekran kartı belleğini en çok oyunun kendisi doldurdu. Doku kalitesini "
                    "ya da çözünürlüğü düşürmek takılmaları azaltır."))
        return (tr("Ekran kartı belleğinin büyük kısmını oyun dışındaki programlar kullanıyordu. "
                "Tarayıcıyı ve video oynatan programları kapatmak yardımcı olabilir."))
    if not worst.culprit_is_game:
        return tr('Oynarken {culprit} programını kapatmak takılmaları azaltabilir.').format(
                culprit=worst.culprit)
    if worst.resource == "mem":
        return (tr("Belleği en çok oyunun kendisi kullanıyordu. Arka plandaki programları "
                "kapatmak ya da oyunun doku kalitesini düşürmek yardımcı olabilir."))
    if worst.resource == "cpu":
        return (tr("İşlemciyi en çok oyunun kendisi kullanıyordu. Oyunun grafik ayarlarını "
                "(özellikle gölge ve çizim mesafesi) düşürmek yardımcı olabilir."))
    if worst.resource == "core":
        return (tr("Oyun tek bir işlemci çekirdeğine yükleniyor. Oyunda FPS sınırı koymak ya da "
                "kalabalık sahneleri etkileyen ayarları (çizim mesafesi, nüfus yoğunluğu) "
                "düşürmek yardımcı olabilir."))
    if worst.resource == "gpu":
        return (tr("Ekran kartı sınırda çalıştı. Çözünürlüğü ya da grafik kalitesini düşürmek "
                "ya da oyunda FPS sınırı koymak daha akıcı bir oyun sağlar."))
    return (tr("Diski en çok oyunun kendisi kullanıyordu. Bu genelde yükleme ekranlarında "
            "olur; oyun bir SSD'ye kuruluysa daha az hissedilir."))


# %1 düşük FPS ortalamanın bu oranının altına inerse "sert düşüş" sayılır.
DROP_RATIO = 0.5


def _fps_summary(samples: list[Sample]) -> FpsSummary | None:
    measured_fps = [s for s in samples if s.fps is not None and s.fps_low is not None]
    if not measured_fps:
        return None
    average = sum(s.fps for s in measured_fps) / len(measured_fps)
    summary = FpsSummary(
        average=average,
        low=sum(s.fps_low for s in measured_fps) / len(measured_fps),
        spikes=sum(s.frame_spikes for s in measured_fps),
    )
    worst = min(measured_fps, key=lambda s: s.fps_low)
    if worst.fps_low < average * DROP_RATIO:
        level, resource = sample_strain(worst)
        summary.worst_ts, summary.worst_low = worst.ts, worst.fps_low
        summary.worst_resource = resource if level > 0 else ""
    return summary


def _fps_lines(summary: FpsSummary) -> list[str]:
    lines = [tr("Oyun ortalama {v} FPS ile aktı; en yavaş karelerde (%1 düşük) {v2} FPS'e indi.").format(
            v=round(summary.average), v2=round(summary.low))]
    if summary.spikes:
        lines.append(tr('Oturum boyunca {spikes} kez gözle görülebilecek takılma (normalden çok uzun süren '
                        'kare) oldu.').format(spikes=summary.spikes))
    if summary.worst_ts is not None:
        when = tr('En sert düşüş saat {worst_ts:%H:%M} civarındaydı ({v} FPS)').format(
                worst_ts=summary.worst_ts, v=round(summary.worst_low))
        if summary.worst_resource:
            lines.append(tr('{when}; o sırada {v} zorlanıyordu.').format(
                    when=when, v=tr(RESOURCE_NAMES[summary.worst_resource])))
        else:
            lines.append(tr('{when}; o anda bilgisayarın kaynakları rahattı. Bu tür düşüşler genelde oyunun '
                            'kendisinden kaynaklanır (yeni bölüm yüklemesi, gölgelendirici derleme).').format(
                                    when=when))
    return lines


def analyze(samples: list[Sample], game_name: str = "", memory_gb: int = 0) -> Report | None:
    """Bir oturumun örneklerinden rapor üretir. Örnek yoksa None döner.

    `memory_gb` verilirse (bilgisayarın toplam belleği) bellek sıkışmasında
    donanımla ilgili öneri de eklenir.
    """
    if not samples:
        return None
    game_name = game_name or tr("Oyun")

    count = len(samples)
    available = {r for r in OPTIONAL if any(measured(s, r) for s in samples)}
    has_gpu = "gpu" in available
    strains = [sample_strain(s)[0] for s in samples]
    score = round(0.6 * _percentile(strains, 0.95) + 0.4 * sum(strains) / count)
    label, level = score_level(score)

    def mean(resource: str) -> float:
        # Yalnızca kaynağın okunabildiği ölçümlerin ortalaması.
        values = [value_of(s, resource) for s in samples if measured(s, resource)]
        return sum(values) / len(values) if values else 0.0

    average = {r: mean(r) for r in RESOURCES}
    peak = {r: max(value_of(s, r) for s in samples) for r in RESOURCES}
    game_average = {
        r: sum(getattr(s, f"game_{r}") for s in samples) / count for r in ("cpu", "mem", "gpu")
    }
    game_average["vram"] = sum(s.game_gpu_mem for s in samples) / count
    over = {
        r: sum(1 for s in samples if value_of(s, r) >= THRESHOLDS[r]) / count * 100
        for r in RESOURCES
    }
    worst = _find_worst(samples, game_name)

    fps = _fps_summary(samples)
    lines: list[str] = _fps_lines(fps) if fps else []
    if worst is None:
        lines.append(tr("Bilgisayarın bu oturumda hiç zorlanmadı; ölçülen bütün kaynaklar hep rahattı."))
    else:
        lines.append(_headline(worst))
        for r in RESOURCES:
            if over[r] < 5:
                continue
            if r in TEMPERATURES:
                part = tr("ekran kartı") if r == "temp" else tr("işlemci")
                lines.append(tr("Oturumun {v} kadarında {part} {v2}°C'nin üzerindeydi.").format(
                        v=_pct(over[r]), part=part, v2=round(THRESHOLDS[r])))
            elif r == "vram":
                lines.append(tr('Oturumun {v} kadarında ekran kartı belleği neredeyse doluydu.').format(
                        v=_pct(over[r])))
            else:
                lines.append(
                    tr('Oturumun {v} kadarında {v2} sınıra yakın çalıştı.').format(
                            v=_pct(over[r]), v2=tr(RESOURCE_NAMES[r]))
                )
        if score >= 25:
            lines.append(_advice(worst))
            if worst.resource == "mem" and 0 < memory_gb <= 8:
                lines.append(tr('Bilgisayarında {memory_gb} GB bellek var; günümüz oyunlarının çoğu için 16 '
                                'GB önerilir.').format(memory_gb=memory_gb))
        else:
            lines.append(tr("Bu kısa süreli bir yükselmeydi; genel olarak bilgisayarın rahattı."))
    if not has_gpu:
        lines.append(tr("Not: Bu oturumda ekran kartı ölçülemedi; ekran kartından kaynaklanan "
                     "takılmalar bu rapora yansımaz."))

    return Report(score, label, level, average, peak, game_average, over, worst, available, lines, fps)


# Önceki oturumlarla karşılaştırmada "belirgin fark" sayılan not farkı
NOTABLE_DIFF = 15


def compare_to_history(score: int, previous: list[int]) -> str | None:
    """Bu oturumun notunu aynı oyunun önceki oturumlarıyla karşılaştırır.

    Anlamlı bir karşılaştırma için en az 3 önceki oturum gerekir.
    """
    if len(previous) < 3:
        return None
    average = round(sum(previous) / len(previous))
    if score - average >= NOTABLE_DIFF:
        return (tr('Bu oturum, bu oyundaki ortalamandan ({average}) belirgin şekilde daha zorlu geçti. Yeni '
                   'bir güncelleme, arka planda açık kalan bir program ya da ısınma sebep olabilir.').format(
                           average=average))
    if average - score >= NOTABLE_DIFF:
        return tr('Bu oturum, bu oyundaki ortalamandan ({average}) belirgin şekilde daha rahat geçti.').format(
                average=average)
    return tr('Bu oturum, bu oyundaki ortalamana ({average}) yakın.').format(average=average)


TABLE_NAMES = {"cpu": N_("İşlemci"), "core": N_("En yoğun çekirdek"), "mem": N_("Bellek"), "disk": N_("Disk"),
               "gpu": N_("Ekran kartı"), "vram": N_("Ekran kartı belleği"), "temp": N_("Ekran kartı sıcaklığı"),
               "ctemp": N_("İşlemci sıcaklığı")}


def as_text(result: Report, game_name: str, started: datetime, duration: str,
            extra: list[str] | None = None) -> str:
    """Raporu paylaşılabilir düz metne çevirir (forum, Discord vb. için)."""
    lines = [
        tr('PwR Hub performans raporu: {game_name}').format(game_name=game_name),
        f"{started:%d.%m.%Y %H:%M} · {duration}",
        tr('Zorlanma notu: {score}/100 ({label})').format(score=result.score, label=result.label),
        "",
    ]
    lines += [f"- {line}" for line in result.lines + (extra or [])]
    if result.fps:
        lines += ["", tr('FPS: ortalama {v}, %1 düşük {v2}, takılma karesi {spikes}').format(
                v=round(result.fps.average), v2=round(result.fps.low), spikes=result.fps.spikes)]
    lines += ["", tr("Kaynak: ortalama / en yüksek")]
    for resource in RESOURCES:
        if resource in OPTIONAL and resource not in result.available:
            continue
        lines.append(f"{tr(TABLE_NAMES[resource])}: {format_value(resource, result.average[resource])}"
                     f" / {format_value(resource, result.peak[resource])}")
    return "\n".join(lines)
