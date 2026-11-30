"""FPS ve kare süresi ölçümü (yalnızca Windows).

Ölçüm, Intel'in açık kaynaklı (MIT lisanslı) PresentMon aracıyla yapılır.
PresentMon oyunun ekrana gönderdiği her kareyi Windows'un kendi olay kayıt
sistemiyle (ETW) izler: oyuna hiçbir şey enjekte edilmez, hile koruma
sistemleri sorun çıkarmaz, oyunun ayarlarına dokunulmaz.

Windows bu olayları yalnızca yöneticilere ve "Performans Günlüğü
Kullanıcıları" grubundaki hesaplara gösterir. PwR Hub yönetici olarak
çalışmadığından, kullanıcı bir kez izin verip hesabını bu gruba ekler
(oturum kapatıp açınca geçerli olur). İzin yoksa FPS ölçümü sessizce kapalı
kalır; diğer ölçümler etkilenmez.

PresentMon yalnızca bir oyun açıkken çalışır ve oyun kapanınca durdurulur.
"""

from __future__ import annotations

import csv
import logging
import os
import subprocess
import sys
import threading
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from pwrhub.i18n import tr

log = logging.getLogger(__name__)

SESSION_NAME = "PwRHubFps"
KEY_ENABLED = "fps_enabled"
# Performans Günlüğü Kullanıcıları (Performance Log Users) grubunun sabit kimliği;
# grubun adı Windows'un diline göre değiştiği için kimlik kullanılır.
PERF_LOG_USERS_SID = "S-1-5-32-559"
ADMINS_SID = "S-1-5-32-544"

# Kare süresi sütununun PresentMon sürümlerine göre adları.
_FRAME_COLUMNS = ("MsBetweenPresents", "FrameTime", "msBetweenPresents")
# Bir ölçüm aralığında en az bu kadar kare yoksa FPS hesaplanmaz.
MIN_FRAMES = 5
# Bellekte en fazla bu kadar kare tutulur (ölçüm alınmazsa taşmasın).
MAX_FRAMES = 20000


@dataclass
class FrameStats:
    fps: float          # ortalama FPS
    fps_low: float      # %1 düşük FPS (en yavaş %1'lik karelerin sınırı)
    spikes: int         # takılma karesi sayısı (ortancanın çok üzerinde süren kareler)
    frames: int


def _percentile(ordered: list[float], fraction: float) -> float:
    return ordered[min(int(len(ordered) * fraction), len(ordered) - 1)]


def is_spike(frame_ms: float, median_ms: float) -> bool:
    """Kare, ortanca karenin iki katından uzun ve en az 8 ms fazla sürdüyse
    gözle görülür bir takılmadır."""
    return frame_ms > 2 * median_ms and frame_ms - median_ms >= 8


def summarize(frame_ms: list[float]) -> FrameStats | None:
    """Kare sürelerinden (ms) FPS özetini çıkarır."""
    frames = [ms for ms in frame_ms if 0 < ms < 5000]
    if len(frames) < MIN_FRAMES:
        return None
    ordered = sorted(frames)
    average = sum(frames) / len(frames)
    median = _percentile(ordered, 0.5)
    return FrameStats(
        fps=1000 / average,
        fps_low=1000 / _percentile(ordered, 0.99),
        spikes=sum(1 for ms in frames if is_spike(ms, median)),
        frames=len(frames),
    )


class FrameCollector:
    """PresentMon'dan gelen kareleri süreç kimliğine göre biriktirir."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frames: dict[int, deque[float]] = {}

    def add(self, pid: int, frame_ms: float) -> None:
        with self._lock:
            self._frames.setdefault(pid, deque(maxlen=MAX_FRAMES)).append(frame_ms)

    def take(self, pids: set[int]) -> FrameStats | None:
        """Oyunun süreçlerine ait kareleri alır. Oyunun birden fazla süreci kare
        çiziyorsa (ör. başlatıcı penceresi) en çok kare çizen esas alınır."""
        with self._lock:
            mine = {pid: self._frames.pop(pid) for pid in pids if pid in self._frames}
        if not mine:
            return None
        return summarize(list(max(mine.values(), key=len)))

    def clear(self) -> None:
        with self._lock:
            self._frames.clear()


def parse_lines(lines, collector: FrameCollector) -> None:
    """PresentMon'un CSV çıktısını okur (ilk satır başlıktır)."""
    reader = csv.reader(lines)
    pid_col = frame_col = None
    for row in reader:
        if pid_col is None:
            if "ProcessID" in row:
                pid_col = row.index("ProcessID")
                frame_col = next((row.index(c) for c in _FRAME_COLUMNS if c in row), None)
                log.info("PresentMon sütunları: %s", ",".join(row))
                if frame_col is None:
                    log.warning("PresentMon çıktısında kare süresi sütunu yok: %s", row)
                    return
            continue
        try:
            collector.add(int(row[pid_col]), float(row[frame_col]))
        except (IndexError, ValueError):
            continue   # özet ya da hata satırı


def bundled_exe() -> Path | None:
    """Paketle gelen PresentMon dosyası (yoksa None)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    exe = base / "pwrhub" / "tools" / "PresentMon.exe"
    return exe if exe.is_file() else None


def _in_group(sid_text: str) -> bool:
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.windll.advapi32
    sid = ctypes.c_void_p()
    if not advapi.ConvertStringSidToSidW(sid_text, ctypes.byref(sid)):
        return False
    try:
        member = wintypes.BOOL()
        if not advapi.CheckTokenMembership(None, sid, ctypes.byref(member)):
            return False
        return bool(member.value)
    finally:
        ctypes.windll.kernel32.LocalFree(sid)


def has_permission() -> bool:
    """Bu hesap kare olaylarını okuyabilir mi?"""
    if sys.platform != "win32":
        return False
    try:
        return _in_group(PERF_LOG_USERS_SID) or _in_group(ADMINS_SID)
    except (OSError, AttributeError):
        log.debug("Grup üyeliği okunamadı", exc_info=True)
        return False


def current_user_sid() -> str:
    """Oturum açmış kullanıcının güvenlik kimliği (SID)."""
    try:
        out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True,
                             timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        row = next(csv.reader([out.stdout.strip()]), [])
        return row[-1] if row and row[-1].startswith("S-1-") else ""
    except (OSError, subprocess.SubprocessError):
        return ""


class PermissionCancelled(Exception):
    """Kullanıcı Windows'un yönetici izni penceresinde "Hayır" dedi."""


def request_permission() -> None:
    """Hesabı "Performans Günlüğü Kullanıcıları" grubuna ekler. Windows yönetici
    izni sorar; değişiklik oturum kapatıp açınca geçerli olur."""
    sid = current_user_sid()
    if not sid:
        raise OSError(tr("Kullanıcı kimliği okunamadı."))
    command = (f"Add-LocalGroupMember -SID '{PERF_LOG_USERS_SID}' -Member '{sid}' "
               "-ErrorAction SilentlyContinue")
    try:
        os.startfile("powershell.exe", "runas",  # noqa: S606
                     f'-NoProfile -WindowStyle Hidden -Command "{command}"')
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1223:
            raise PermissionCancelled() from exc
        raise


class FpsReader:
    """Oyun açıkken PresentMon'u arka planda çalıştırır."""

    def __init__(self, exe: Path | None = None) -> None:
        self._exe = exe if exe is not None else bundled_exe()
        self.collector = FrameCollector()
        self._process: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._failures = 0

    @property
    def available(self) -> bool:
        return self._exe is not None and self._failures < 3 and has_permission()

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self) -> None:
        if self.running or not self.available:
            return
        self.stop()
        try:
            self._process = subprocess.Popen(
                [str(self._exe), "--output_stdout", "--session_name", SESSION_NAME,
                 "--stop_existing_session"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            self._failures += 1
            log.warning("PresentMon başlatılamadı", exc_info=True)
            return
        self._thread = threading.Thread(target=self._read, args=(self._process,), name="fps", daemon=True)
        self._thread.start()

    def _read(self, process: subprocess.Popen) -> None:
        try:
            parse_lines(process.stdout, self.collector)
        except (OSError, ValueError):
            log.debug("PresentMon çıktısı okunamadı", exc_info=True)
        code = process.wait()
        if process is self._process and code not in (0, None):
            self._failures += 1
            log.warning("PresentMon durdu (çıkış kodu %s)", code)

    def take(self, pids: set[int]) -> FrameStats | None:
        return self.collector.take(pids) if self._process is not None else None

    def stop(self) -> None:
        process, self._process = self._process, None
        self.collector.clear()
        if process is None:
            return
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
        # PresentMon sonlandırıldığında Windows'taki izleme oturumu açık kalır;
        # kapatılmazsa bir sonraki açılışa kadar az da olsa bellek tutar.
        try:
            subprocess.run(["logman", "stop", SESSION_NAME, "-ets"], capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError):
            pass
