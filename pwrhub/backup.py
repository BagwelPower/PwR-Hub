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
from pwrhub.i18n import tr

log = logging.getLogger(__name__)

KEEP = 5
_PREFIX = "pwrhub-"


def backups_dir(db_path: Path) -> Path:
    path = Path(db_path).parent / "yedekler"
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_backups(db_path: Path) -> list[Path]:
    """Yedekler, en yeniden en eskiye (dosyanın yazıldığı ana göre; bilgisayarın
    saati geri gitse de en yeni yedek hemen silinmez)."""
    def written(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0
    return sorted(backups_dir(db_path).glob(f"{_PREFIX}*.db"), key=lambda p: (written(p), p.name), reverse=True)


def make_backup(db_path: Path, today: date | None = None) -> Path | None:
    """Veritabanının tutarlı bir kopyasını alır (açıkken bile güvenlidir).

    Kopya sağlam değilse (veritabanı sinsice bozulmaya başlamışsa) kaydedilmez
    ve eski sağlam yedekler silinmez; None döner.
    """
    today = today or date.today()
    target = backups_dir(db_path) / f"{_PREFIX}{today.isoformat()}.db"
    tmp = target.with_suffix(".tmp")
    for pattern in ("*.tmp", "*.tmp-wal", "*.tmp-shm"):   # önceki başarısız denemelerden kalanlar
        for stale in backups_dir(db_path).glob(pattern):
            stale.unlink(missing_ok=True)
    source = sqlite3.connect(str(db_path))
    dest = None
    try:
        dest = sqlite3.connect(str(tmp))
        with dest:
            source.backup(dest)   # SQLite'ın kendi yedekleme işlemi
        # Yedek tek dosya olsun (WAL kipi yanında ek dosyalar açar).
        dest.execute("PRAGMA journal_mode = DELETE")
    except Exception:
        if dest is not None:
            dest.close()
            dest = None
        for suffix in ("", "-wal", "-shm"):   # yarım kopya yer kaplamasın
            Path(str(tmp) + suffix).unlink(missing_ok=True)
        raise
    finally:
        if dest is not None:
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
    if (backups_dir(db_path) / f"{_PREFIX}{today.isoformat()}.db").exists():
        return False   # bugünün yedeği zaten var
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
                tr("PwR Hub'ın veritabanı şu an açılamıyor (başka bir program kullanıyor olabilir ya da "
                   'disk dolu olabilir). Ayrıntı: {exc}').format(exc=exc)) from exc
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
        _put_back(moved)   # yarım kalan taşımayı geri al
        raise DatabaseUnavailable(
            tr('Veritabanı bozuk ama kenara alınamadı (dosya kullanımda olabilir): {exc}').format(
                    exc=exc)) from exc

    try:
        return _restore_or_start_fresh(db_path, broken)
    except DatabaseUnavailable:
        _put_back(moved)
        raise
    except Exception as exc:   # beklenmeyen hata: bozuk dosyayı yerine koy, sonraki açılışta yeniden denensin
        _put_back(moved)
        raise DatabaseUnavailable(tr('Veritabanı kurtarılamadı: {exc}').format(exc=exc)) from exc


def _put_back(moved: list[tuple[Path, Path]]) -> None:
    """Kenara alınan dosyaları eski yerlerine geri koyar (yarım kalan kurtarmada)."""
    for target, original in reversed(moved):
        try:
            Path(original).unlink(missing_ok=True)
            target.replace(original)
        except OSError:
            log.error("Dosya geri konamadı: %s", target)


def _restore_or_start_fresh(db_path: Path, broken: Path) -> tuple[Database, str]:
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
            tr('Veritabanı dosyası bozulmuştu. Verilerin {day} tarihli yedekten geri yüklendi; o tarihten '
               'sonraki oturumlar kayıp olabilir. Bozuk dosya silinmedi: {name}').format(
                       day=day, name=broken.name)
        )
    try:
        db = Database(db_path)
    except sqlite3.Error as exc:
        # Yarım oluşturulan dosyalar kalmasın: bozuk dosya geri konunca bir
        # sonraki açılışta onun üzerine işlenmesinler.
        for suffix in ("", "-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        raise DatabaseUnavailable(tr('Yeni veritabanı da oluşturulamadı: {exc}').format(exc=exc)) from exc
    return db, (
        tr('Veritabanı dosyası bozulmuştu ve kullanılabilir bir yedek bulunamadı. PwR Hub temiz bir '
           'veritabanıyla başladı; oyunların yeniden taranacak. Bozuk dosya silinmedi: {name}').format(
                   name=broken.name)
    )
