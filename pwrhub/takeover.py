"""Eski sürüm açıkken yeni sürümün açılması.

PwR Hub pencere kapatılınca tepside çalışmaya devam eder. Kullanıcı yeni
sürümü indirip açtığında eski sürüm hâlâ açıksa, tek kopya kuralı yüzünden
yeni sürüm eskisinin penceresini öne getirip kapanırdı; kullanıcı da eski
sürümü görmeye devam ederdi. Bu modül, açık olan kopyanın sürümünü dosyasından
okur; daha eskiyse onu kapatır ve yeni sürüm açılır.
"""

from __future__ import annotations

import logging
import os
import sys

log = logging.getLogger(__name__)

EXE_NAME = "pwrhub.exe"


def file_version(path: str) -> tuple[int, ...]:
    """Windows dosyasının sürüm bilgisi (ör. (1, 2, 2, 0)); okunamazsa ()."""
    if sys.platform != "win32":
        return ()
    import ctypes
    from ctypes import wintypes

    version = ctypes.windll.version
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        return ()
    buffer = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, buffer):
        return ()
    pointer = ctypes.c_void_p()
    length = wintypes.UINT()
    if not version.VerQueryValueW(buffer, "\\", ctypes.byref(pointer), ctypes.byref(length)) or not length.value:
        return ()

    class FixedFileInfo(ctypes.Structure):
        _fields_ = [(name, wintypes.DWORD) for name in (
            "signature", "struc_version", "file_version_ms", "file_version_ls", "product_version_ms",
            "product_version_ls", "file_flags_mask", "file_flags", "file_os", "file_type",
            "file_subtype", "file_date_ms", "file_date_ls")]

    info = ctypes.cast(pointer, ctypes.POINTER(FixedFileInfo)).contents
    return (info.file_version_ms >> 16, info.file_version_ms & 0xFFFF,
            info.file_version_ls >> 16, info.file_version_ls & 0xFFFF)


def parse(version: str) -> tuple[int, ...]:
    import re

    numbers = [int(n) for n in re.findall(r"\d+", version)][:4]
    return tuple(numbers + [0] * (4 - len(numbers)))


def _ours() -> set[int]:
    """Bu sürecin kendisi ve atası olan süreçler (tek dosyalık .exe iki süreçle çalışır)."""
    import psutil

    ids = {os.getpid()}
    try:
        for parent in psutil.Process().parents():
            ids.add(parent.pid)
    except psutil.Error:
        pass
    return ids


def older_instances(current: str, version_of=file_version) -> list:
    """Açık olan, bu sürümden eski PwR Hub süreçleri."""
    import psutil

    mine, wanted = _ours(), parse(current)
    found = []
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            if (proc.info["name"] or "").lower() != EXE_NAME or proc.pid in mine:
                continue
            path = proc.info["exe"] or ""
            theirs = version_of(path) if path else ()
        except psutil.Error:
            continue
        # Sürümü okunamayan kopya (çok eski) de eski sayılır.
        if not theirs or theirs < wanted:
            found.append(proc)
    return found


def close_older(current: str, version_of=file_version, timeout: float = 10.0) -> int:
    """Eski kopyaları kapatır; kaç süreç kapatıldığını döndürür."""
    import psutil

    procs = older_instances(current, version_of)
    for proc in procs:
        try:
            log.info("Eski PwR Hub kapatılıyor (pid %s, %s)", proc.pid, proc.info.get("exe"))
            proc.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(procs, timeout=timeout)
    return len(procs)
