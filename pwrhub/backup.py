"""Veritabanı yedekleri ve bozulmaya karşı kurtarma.

- Her gün ilk açılışta veritabanının bir kopyası `yedekler` klasörüne alınır;
  son 5 yedek saklanır, eskileri silinir.
- Veritabanı açılamayacak kadar bozulursa (ör. elektrik kesintisi, disk hatası)
  bozuk dosya kenara alınır ve en yeni yedekten devam edilir. Yedek yoksa
  temiz bir veritabanıyla başlanır. Kullanıcıya ne olduğu söylenir.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
import threading
from datetime import date, datetime
from pathlib import Path

from pwrhub.db import Database

log = logging.getLogger(__name__)

KEEP = 5
_PREFIX = "pwrhub-"


def backups_dir(db_path: Path) -> Path:
    path = Path(db_path).parent / "yedekler"
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_backups(db_path: Path) -> list[Path]:
    """Yedekler, en yeniden en eskiye."""
    return sorted(backups_dir(db_path).glob(f"{_PREFIX}*.db"), reverse=True)


def make_backup(db_path: Path, today: date | None = None) -> Path:
    """Veritabanının tutarlı bir kopyasını alır (açıkken bile güvenlidir)."""
    today = today or date.today()
    target = backups_dir(db_path) / f"{_PREFIX}{today.isoformat()}.db"
    tmp = target.with_suffix(".tmp")
    source = sqlite3.connect(str(db_path))
    dest = sqlite3.connect(str(tmp))
    try:
        with dest:
            source.backup(dest)   # SQLite'ın kendi yedekleme işlemi
    finally:
        dest.close()
        source.close()
    tmp.replace(target)
    for old in list_backups(db_path)[KEEP:]:
        old.unlink(missing_ok=True)
    return target


def backup_if_due(db_path: Path, today: date | None = None) -> bool:
    """Bugün yedek alınmadıysa alır. Yedek alındıysa True."""
    today = today or date.today()
    if not Path(db_path).exists():
        return False
    newest = list_backups(db_path)
    if newest and newest[0].name == f"{_PREFIX}{today.isoformat()}.db":
        return False
    try:
        make_backup(db_path, today)
        return True
    except (OSError, sqlite3.Error) as exc:
        log.warning("Yedek alınamadı: %s", exc)
        return False


def backup_in_background(db_path: Path) -> threading.Thread:
    """Yedeği arayüzü bekletmeden alır."""
    thread = threading.Thread(target=backup_if_due, args=(db_path,), name="yedek", daemon=True)
    thread.start()
    return thread


def _is_healthy(path: Path) -> bool:
    try:
        conn = sqlite3.connect(str(path))
        try:
            return conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def open_database(db_path: Path) -> tuple[Database, str]:
    """Veritabanını açar; bozuksa kurtarır.

    Döndürdüğü metin boşsa her şey yolundadır; değilse kullanıcıya
    gösterilecek açıklamadır.
    """
    db_path = Path(db_path)
    try:
        return Database(db_path), ""
    except sqlite3.DatabaseError as exc:
        log.error("Veritabanı açılamadı: %s", exc)

    # Bozuk dosyayı (ve yanındaki WAL dosyalarını) silmeden kenara al.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    broken = db_path.with_name(f"pwrhub-bozuk-{stamp}.db")
    for suffix in ("", "-wal", "-shm"):
        part = Path(str(db_path) + suffix)
        if part.exists():
            part.replace(Path(str(broken) + suffix))

    for candidate in list_backups(db_path):
        if _is_healthy(candidate):
            shutil.copyfile(candidate, db_path)
            day = candidate.stem.removeprefix(_PREFIX)
            return Database(db_path), (
                "Veritabanı dosyası bozulmuştu. Verilerin " f"{day} tarihli yedekten geri yüklendi; "
                "o tarihten sonraki oturumlar kayıp olabilir. Bozuk dosya silinmedi: " f"{broken.name}"
            )
    return Database(db_path), (
        "Veritabanı dosyası bozulmuştu ve kullanılabilir bir yedek bulunamadı. PwR Hub temiz "
        "bir veritabanıyla başladı; oyunların yeniden taranacak. Bozuk dosya silinmedi: "
        f"{broken.name}"
    )
