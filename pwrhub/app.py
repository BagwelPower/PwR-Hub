"""Uygulamanın giriş noktası."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from pwrhub import (
    __version__,
    autostart,
    backup,
    config,
    crash,
    i18n,
    selfupdate,
    single_instance,
    takeover,
)
from pwrhub.i18n import tr
from pwrhub.ui import style
from pwrhub.ui.icon import app_icon
from pwrhub.ui.main_window import MainWindow


def _setup_logging() -> None:
    """Günlüğü veri klasöründeki pwrhub.log dosyasına yazar.

    Tek dosyalık .exe'nin konsol penceresi olmadığı için sorunları (ör. ekran
    kartının neden ölçülemediğini) görmenin yolu bu dosyadır. Dosya 500 KB'ı
    geçince eskisi pwrhub.log.1 olarak saklanır; yalnızca yerelde durur.
    """
    handlers: list[logging.Handler] = []
    try:
        handlers.append(RotatingFileHandler(
            config.data_dir() / "pwrhub.log", maxBytes=500_000, backupCount=1, encoding="utf-8"))
    except OSError:
        pass   # dosyaya yazılamıyorsa günlük tutulmaz; uygulama yine çalışır
    if sys.stderr is not None:
        # Konsolun dili Türkçe karakterleri desteklemiyorsa (ör. İngilizce
        # Windows) günlük yazarken hata çıkmasın; yazılamayan harf "?" olur.
        try:
            sys.stderr.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Beklenmeyen hatalar günlüğe yazılsın ve kullanıcıya bildirilsin.
    crash.install()


def _argument(name: str) -> str | None:
    """Komut satırında `name`den sonra gelen değer (yoksa None)."""
    if name in sys.argv:
        index = sys.argv.index(name)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return None


def _after_update() -> bool:
    """Güncellemeden sonra çağrıldıysak eski sürüm kapanana kadar bekler.
    Taşınabilir sürümün yeni dosyası kendini yerine koyduysa True döner
    (bu süreç hemen çıkar; asıl PwR Hub yerine konan dosyadan açılır)."""
    pid = _argument("--after-update")
    if pid and pid.isdigit():
        selfupdate.wait_for_exit(int(pid))
    target = _argument("--finish-update")
    if target:
        if selfupdate.finish_portable(Path(target)):
            return True
        logging.getLogger("pwrhub").error("Güncelleme tamamlanamadı; bu kopya açılıyor")
    return False


def main() -> int:
    _setup_logging()
    logging.getLogger("pwrhub").info("PwR Hub %s açılıyor (süreç %s, %s)", __version__, os.getpid(), sys.argv[1:])
    if _after_update():
        return 0
    i18n.set_language(i18n.startup_language(config.data_dir(), existing_user=config.db_path().exists()))

    app = QApplication(sys.argv)
    app.setApplicationName("PwR Hub")
    app.setStyle("Fusion")  # her Windows sürümünde aynı görünüm
    app.setStyleSheet(style.STYLESHEET)
    app.setWindowIcon(app_icon())
    crash.attach_ui()   # hata pencereleri her iş parçacığından arayüze yönlendirilsin
    # Pencere tepsiye küçülünce uygulama kapanmasın; çıkışı pencere kendisi yönetir.
    app.setQuitOnLastWindowClosed(False)

    # Aynı anda tek kopya çalışsın: iki kopya aynı oturumu iki kez kaydederdi.
    # Zaten açıksa açık olan pencereyi öne getirip çıkarız.
    lock = QLockFile(str(config.data_dir() / "pwrhub.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100) and getattr(sys, "frozen", False) and takeover.close_older(__version__):
        # Açık olan kopya daha eski bir sürümdü ve kapatıldı; yeni sürüm açılsın.
        lock.tryLock(5000)
    if not lock.isLocked():
        if single_instance.send_to_running():
            return 0
        QMessageBox.information(
            None, tr("PwR Hub zaten çalışıyor"),
            tr("PwR Hub arka planda açık. Saatin yanındaki bildirim alanındaki "
            "simgesine tıklayarak pencereyi açabilirsin."),
        )
        return 0

    db_path = config.db_path()
    try:
        db, recovery_note = backup.open_database(db_path)
    except backup.DatabaseUnavailable as exc:
        logging.getLogger("pwrhub").error("%s", exc)
        QMessageBox.critical(None, tr("PwR Hub açılamadı"),
                             tr("{exc}\n\nBilgisayarı yeniden başlatıp tekrar dene. Verilerine dokunulmadı.")
                             .format(exc=exc))
        lock.unlock()
        return 1
    # İkinci açılışları dinlemeye ancak veritabanı açıldıktan sonra başla.
    server = single_instance.InstanceServer()
    single_instance.hold_mutex()
    window = MainWindow(db, db_path)
    server.message.connect(lambda _message: window.show_window())
    if recovery_note:
        QTimer.singleShot(300, lambda: QMessageBox.warning(window, tr("Veritabanı kurtarıldı"), recovery_note))
    backup.backup_in_background(db_path)   # günde bir yedek
    selfupdate.cleanup_old()   # önceki güncellemeden kalan dosyalar
    # "Windows açılınca başlat" kaydı başka (eski) bir dosyayı gösteriyorsa bu sürüme çevir.
    if getattr(sys, "frozen", False) and autostart.is_enabled():
        autostart.refresh()
    # Windows açılışında "--minimized" ile başlar: pencere açılmaz, tepside bekler.
    if not ("--minimized" in sys.argv and window.has_tray):
        window.show()
    update_file = _argument("--selftest-update")
    if update_file:
        # Derleme sunucusu için: tek tıkla güncellemenin son adımını (indirilen
        # dosyayı uygulayıp kapanma) gerçek uygulamada dener.
        def _apply_test_update() -> None:
            try:
                selfupdate.apply(Path(update_file), selfupdate.install_kind())
            except Exception:
                logging.getLogger("pwrhub").exception("Güncelleme denemesi başarısız")
            window.quit()
        QTimer.singleShot(3000, _apply_test_update)
    elif "--selftest" in sys.argv:
        # Paketin (ör. .exe) açılıp düzgün kapanabildiğini sınamak için:
        # birkaç saniye çalışıp kendiliğinden çıkar.
        QTimer.singleShot(4000, window.quit)
    try:
        return app.exec()
    finally:
        # Pencereyi Qt uygulamasından ÖNCE yok et. Sıra Python'a bırakılırsa
        # kapanışta (resimler, simgeler serbest bırakılırken) çökme olabiliyor.
        window.deleteLater()
        app.processEvents()
        window = None   # Python tarafındaki son başvuruyu bırak
        server.close()
        db.close()
        lock.unlock()
        logging.getLogger("pwrhub").info("PwR Hub kapandı (süreç %s)", os.getpid())


def run() -> None:
    """Uygulamayı çalıştırır ve süreci kapatır."""
    code = main()
    if getattr(sys, "frozen", False):
        # Paketlenmiş uygulamada işi biten süreç hemen kapansın: arka planda
        # takılı kalan bir iş parçacığı kapanışı bekletmesin (güncellemede
        # eski sürümün tamamen kapanması gerekir).
        logging.shutdown()
        os._exit(code)
    raise SystemExit(code)


if __name__ == "__main__":
    run()
