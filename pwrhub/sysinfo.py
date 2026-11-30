"""Bilgisayarın donanım ve sistem bilgisi (yalnızca okuma, yerelde kalır).

İşlemci modeli, bellek, ekran kartları, Windows sürümü ve disklerin doluluğu.
Windows'ta bilgiler kayıt defterinden okunur; okunamayan alan boş kalır.
"""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass, field

import psutil

from pwrhub import registry

GB = 1024 ** 3
CPU_KEY = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
DISPLAY_KEY = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
WINVER_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"

# Gerçek ekran kartı olmayan sanal sürücüler
_VIRTUAL_GPU = ("basic display", "basic render", "remote display", "virtual", "parsec", "idd",
                "hyper-v", "vmware", "svga")

# Bu oranın ve miktarın altında boş yer kalınca uyarı verilir.
LOW_DISK_RATIO = 0.10
LOW_DISK_BYTES = 20 * GB


@dataclass
class Gpu:
    name: str
    memory: int = 0   # bayt (bilinmiyorsa 0)


@dataclass
class Disk:
    mount: str        # "C:\\" ya da "/"
    total: int
    free: int

    @property
    def free_ratio(self) -> float:
        return self.free / self.total if self.total else 1.0

    @property
    def low(self) -> bool:
        return self.free_ratio < LOW_DISK_RATIO and self.free < LOW_DISK_BYTES


@dataclass
class SystemInfo:
    cpu: str = ""
    cores: int = 0              # fiziksel çekirdek
    threads: int = 0            # mantıksal işlemci
    memory: int = 0             # toplam bellek, bayt
    gpus: list[Gpu] = field(default_factory=list)
    os: str = ""
    disks: list[Disk] = field(default_factory=list)

    @property
    def memory_gb(self) -> int:
        """Toplam bellek, satış etiketindeki gibi yuvarlanmış GB (ör. 15,9 -> 16)."""
        return round(self.memory / GB) if self.memory else 0

    @property
    def low_disks(self) -> list[Disk]:
        return [d for d in self.disks if d.low]


def _cpu_name() -> str:
    name = str(registry.values(registry.HKLM, CPU_KEY).get("processornamestring", "")).strip()
    if name:
        return " ".join(name.split())
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as handle:
                for line in handle:
                    if line.lower().startswith("model name"):
                        return " ".join(line.split(":", 1)[1].split())
        except OSError:
            pass
    return platform.processor() or ""


def _gpus() -> list[Gpu]:
    found: dict[str, Gpu] = {}
    for sub in registry.subkeys(registry.HKLM, DISPLAY_KEY):
        if not sub.isdigit():
            continue
        data = registry.values(registry.HKLM, f"{DISPLAY_KEY}\\{sub}")
        name = str(data.get("driverdesc", "")).strip()
        if not name or any(word in name.lower() for word in _VIRTUAL_GPU):
            continue
        memory = data.get("hardwareinformation.qwmemorysize") or data.get("hardwareinformation.memorysize") or 0
        if isinstance(memory, bytes):
            memory = int.from_bytes(memory[:8], "little")
        try:
            memory = int(memory)
        except (TypeError, ValueError):
            memory = 0
        if name not in found or memory > found[name].memory:
            found[name] = Gpu(name, memory)
    return list(found.values())


def _os_name() -> str:
    if sys.platform == "win32":
        data = registry.values(registry.HKLM, WINVER_KEY)
        product = str(data.get("productname", "")).strip() or "Windows"
        try:
            build = int(str(data.get("currentbuild", "0")))
        except ValueError:
            build = 0
        if build >= 22000:   # Windows 11 kayıt defterinde hâlâ "Windows 10" yazar
            product = product.replace("Windows 10", "Windows 11")
        version = str(data.get("displayversion", "")).strip()
        return f"{product} {version}".strip()
    return f"{platform.system()} {platform.release()}".strip()


def _disks() -> list[Disk]:
    disks: list[Disk] = []
    seen: set[str] = set()
    try:
        partitions = psutil.disk_partitions(all=False)
    except OSError:
        return disks
    for part in partitions:
        opts = part.opts.lower()
        if sys.platform == "win32" and ("cdrom" in opts or "removable" in opts or "remote" in opts
                                        or not part.fstype):
            continue   # ağ sürücüleri uykudaysa sorgu uzun süre bekletebilir
        if sys.platform != "win32" and (part.mountpoint.startswith(("/snap", "/boot", "/var/lib"))
                                        or part.fstype in ("squashfs", "overlay", "tmpfs")):
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        if part.device in seen or usage.total < GB:
            continue
        seen.add(part.device)
        disks.append(Disk(part.mountpoint, usage.total, usage.free))
    return disks


def collect() -> SystemInfo:
    """Bilgileri toplar. Hiçbir alan hata vermez; okunamayan boş kalır."""
    info = SystemInfo()
    for attr, reader in (("cpu", _cpu_name), ("gpus", _gpus), ("os", _os_name), ("disks", _disks)):
        try:
            setattr(info, attr, reader())
        except Exception:   # tek bir alan okunamazsa diğerleri yine de gelsin
            pass
    try:
        info.cores = psutil.cpu_count(logical=False) or 0
        info.threads = psutil.cpu_count() or 0
        info.memory = psutil.virtual_memory().total
    except Exception:
        pass
    return info


def format_bytes(count: int) -> str:
    if count >= 1000 * GB:
        return f"{count / (1024 * GB):.1f} TB"
    return f"{count / GB:.0f} GB" if count >= 10 * GB else f"{count / GB:.1f} GB"
