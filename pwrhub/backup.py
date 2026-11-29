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


def make_backup(db_path: Path, today: date | None = None) -> Path | None:
    """Veritabanının tutarlı bir kopyasını alır (açıkken bile güvenlidir).

    Kopya sağlam değilse (veritabanı sinsice bozulmaya başlamışsa) kaydedilmez
    ve eski sağlam yedekler silinmez; None döner.
    """
    today = today or date.today()
    target = backups_dir(db_path) / f"{_PREFIX}{today.isoformat()}.db"
    tmp = target.with_suffix(".tmp")
    for stale in backups_dir(db_path).glob("*.tmp"):   # önceki başarısız denemelerden kalanlar
        stale.unlink(missing_ok=True)
    source = sqlite3.connect(str(db_path))
    dest = sqlite3.connect(str(tmp))
    try:
        with dest:
            source.backup(dest)   # SQLite'ın kendi yedekleme işlemi
    except Exception:
        dest.close()
        tmp.unlink(missing_ok=True)   # yarım kopya yer kaplamasın
        raise
    finally:
        dest.close()
        source.close()
    if not _is_healthy(tmp):
        tmp.unlink(missing_ok=True)
        log.error("Veritabanında bozulma belirtisi var; yedek alınmadı, eski yedekler korundu.")
        return None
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
        return make_backup(db_path, today) is not None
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


class DatabaseUnavailable(Exception):
    """Veritabanı geçici bir sebeple açılamadı (kilitli, disk dolu, izin yok).

    Bozulma değildir; dosyaya dokunulmaz ve kullanıcıya mesaj gösterilir."""


def _is_corrupt(path: Path) -> bool:
    """Dosya gerçekten bozuk mu? Kilit ya da disk hatası gibi geçici
    sorunlarda False döner (o durumda dosyaya dokunulmamalı)."""
    try:
        conn = sqlite3.connect(str(path))
        try:
            return conn.execute("PRAGMA quick_check").fetchone()[0] != "ok"
        finally:
            conn.close()
    except sqlite3.OperationalError:
        return False          # kilitli / erişilemiyor: bozuk diyemeyiz
    except sqlite3.DatabaseError:
        return True           # "file is not a database", "malformed" vb.


def open_database(db_path: Path) -> tuple[Database, str]:
    """Veritabanını açar; gerçekten bozuksa kurtarır.

    Döndürdüğü metin boşsa her şey yolundadır; değilse kullanıcıya
    gösterilecek açıklamadır. Geçici sorunlarda DatabaseUnavailable fırlatır.
    """
    db_path = Path(db_path)
    try:
        return Database(db_path), ""
    except sqlite3.DatabaseError as exc:
        if not _is_corrupt(db_path):
            raise DatabaseUnavailable(
                "PwR Hub'ın veritabanı şu an açılamıyor (başka bir program kullanıyor olabilir ya "
                f"da disk dolu olabilir). Ayrıntı: {exc}") from exc
        log.error("Veritabanı bozuk: %s", exc)

    # Bozuk dosyayı (ve yanındaki WAL dosyalarını) silmeden kenara al.
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    broken = db_path.with_name(f"pwrhub-bozuk-{stamp}.db")
    moved: list[tuple[Path, Path]] = []
    try:
        for suffix in ("", "-wal", "-shm"):
            part = Path(str(db_path) + suffix)
            if part.exists():
                target = Path(str(broken) + suffix)
                part.replace(target)
                moved.append((target, part))
    except OSError as exc:
        for target, original in reversed(moved):   # yarım kalan taşımayı geri al
            try:
                target.replace(original)
            except OSError:
                pass
        raise DatabaseUnavailable(
            f"Veritabanı bozuk ama kenara alınamadı (dosya kullanımda olabilir): {exc}") from exc

    for candidate in list_backups(db_path):
        if not _is_healthy(candidate):
            continue
        try:
            shutil.copyfile(candidate, db_path)
            db = Database(db_path)
        except (OSError, sqlite3.Error) as exc:
            log.error("Yedek geri yüklenemedi (%s): %s", candidate.name, exc)
            for suffix in ("", "-wal", "-shm"):
                Path(str(db_path) + suffix).unlink(missing_ok=True)
            continue
        day = candidate.stem.removeprefix(_PREFIX)
        return db, (
            f"Veritabanı dosyası bozulmuştu. Verilerin {day} tarihli yedekten geri yüklendi; "
            f"o tarihten sonraki oturumlar kayıp olabilir. Bozuk dosya silinmedi: {broken.name}"
        )
    try:
        db = Database(db_path)
    except sqlite3.Error as exc:
        raise DatabaseUnavailable(f"Yeni veritabanı da oluşturulamadı: {exc}") from exc
    return db, (
        "Veritabanı dosyası bozulmuştu ve kullanılabilir bir yedek bulunamadı. PwR Hub temiz "
        "bir veritabanıyla başladı; oyunların yeniden taranacak. Bozuk dosya silinmedi: "
        f"{broken.name}"
    )
