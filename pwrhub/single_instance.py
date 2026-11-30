"""Tek kopya: PwR Hub zaten açıksa ikinci açılış var olan pencereyi öne getirir.

İlk kopya yerel bir "kanal" (Windows'ta adlandırılmış boru) açıp dinler. Sonra
açılan kopya bu kanala "göster" mesajı gönderir ve kendisi kapanır. Kanalın
adı kullanıcıya ve veri klasörüne özeldir; başka kullanıcılarla karışmaz.
"""

from __future__ import annotations

import getpass
import hashlib
import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from pwrhub import config

SHOW = "show"
ACK = b"ok"   # ilk kopyanın "mesajı aldım" yanıtı


def channel_name() -> str:
    key = f"{getpass.getuser()}|{config.data_dir()}".encode("utf-8")
    return "PwRHub-" + hashlib.sha1(key).hexdigest()[:12]


MUTEX_NAME = "PwRHubRunningMutex"   # kurulum sihirbazı bu adla uygulamanın açık olduğunu anlar
_mutex = None


def hold_mutex() -> None:
    """Windows'ta, uygulama açık kaldıkça adlandırılmış bir mutex tutar.

    Kurulum ve kaldırma sihirbazı bu sayede "PwR Hub açık, kapat" uyarısı
    verebilir. Windows dışında bir şey yapmaz.
    """
    global _mutex
    if sys.platform != "win32" or _mutex is not None:
        return
    import ctypes

    _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)


def send_to_running(message: str = SHOW, timeout_ms: int = 800) -> bool:
    """Çalışan kopyaya mesaj gönderir; çalışan kopya yoksa False."""
    socket = QLocalSocket()
    socket.connectToServer(channel_name())
    if not socket.waitForConnected(timeout_ms):
        return False
    if sys.platform == "win32":
        # Windows arka plandaki bir programın kendini öne getirmesini engeller.
        # Kullanıcının az önce açtığı bu süreç ön plandadır; bu hakkı çalışan
        # kopyaya devreder (ASFW_ANY). Yoksa pencere yalnızca görev çubuğunda yanıp söner.
        try:
            import ctypes

            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        except (AttributeError, OSError):
            pass
    socket.write(message.encode("utf-8"))
    socket.flush()
    socket.waitForBytesWritten(timeout_ms)
    # Karşı taraf okuyup yanıt verene kadar bekle. Hemen kapatırsak Windows'ta
    # mesaj okunmadan bağlantıyla birlikte kaybolabiliyor. Yanıt gelmezse (ilk
    # kopya meşgul ya da takılmış) False döner; çağıran kullanıcıya bilgi verir.
    acknowledged = socket.waitForReadyRead(timeout_ms * 2) and bytes(socket.readAll()).startswith(ACK)
    socket.disconnectFromServer()
    if socket.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        socket.waitForDisconnected(timeout_ms)
    return acknowledged


class InstanceServer(QObject):
    """İlk kopyanın dinleyicisi. Gelen her mesaj için `message` sinyali verir."""

    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._server = QLocalServer(self)
        self._sockets: list[QLocalSocket] = []
        self._server.newConnection.connect(self._on_connection)
        name = channel_name()
        if not self._server.listen(name):
            # Önceki çökmüş bir kopyadan kalan kanal: temizleyip yeniden dene.
            QLocalServer.removeServer(name)
            self._server.listen(name)

    @property
    def listening(self) -> bool:
        return self._server.isListening()

    def _on_connection(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            self._sockets.append(socket)
            socket.readyRead.connect(self._read_all)
            socket.disconnected.connect(self._drop_closed)
        self._read_all()

    def _read_all(self) -> None:
        for socket in list(self._sockets):
            self._read(socket)

    def _read(self, socket: QLocalSocket) -> None:
        if socket.bytesAvailable():
            text = bytes(socket.readAll()).decode("utf-8", errors="replace").strip()
            if socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
                socket.write(ACK)
                socket.flush()
            if text:
                self.message.emit(text)

    def _drop_closed(self) -> None:
        """Kapanan bağlantıları listeden çıkarıp siler.

        Windows'ta karşı taraf mesajı yazıp hemen kapandığında veri, "okunmaya
        hazır" bildiriminden önce gelebilir; silmeden önce kalan veri okunur.
        """
        for socket in list(self._sockets):
            if socket.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                self._read(socket)
                self._sockets.remove(socket)
                socket.readyRead.disconnect(self._read_all)
                socket.disconnected.disconnect(self._drop_closed)
                socket.deleteLater()

    def close(self) -> None:
        """Dinlemeyi bırakır ve açık bağlantıları güvenle kapatır."""
        for socket in self._sockets:
            socket.readyRead.disconnect(self._read_all)
            socket.disconnected.disconnect(self._drop_closed)
            socket.abort()
        self._sockets.clear()
        self._server.close()
