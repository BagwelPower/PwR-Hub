"""Windows kayıt defterini okumak için küçük yardımcılar.

Tarayıcılar kayıt defterine doğrudan değil bu işlevlerle erişir; böylece
testlerde sahte bir kayıt defteri kullanılabilir. Windows dışında her işlev
boş sonuç döndürür.
"""

from __future__ import annotations

import sys

HKLM = "HKLM"
HKCU = "HKCU"


def _hive(name: str):
    import winreg

    return {HKLM: winreg.HKEY_LOCAL_MACHINE, HKCU: winreg.HKEY_CURRENT_USER}[name]


def subkeys(hive: str, path: str) -> list[str]:
    """Bir anahtarın alt anahtar adları (yoksa boş liste)."""
    if sys.platform != "win32":
        return []
    import winreg

    names = []
    try:
        with winreg.OpenKey(_hive(hive), path) as key:
            index = 0
            while True:
                try:
                    names.append(winreg.EnumKey(key, index))
                except OSError:
                    break
                index += 1
    except OSError:
        pass
    return names


def values(hive: str, path: str) -> dict[str, object]:
    """Bir anahtarın bütün değerleri, küçük harfli adlarla (yoksa boş sözlük)."""
    if sys.platform != "win32":
        return {}
    import winreg

    result: dict[str, object] = {}
    try:
        with winreg.OpenKey(_hive(hive), path) as key:
            index = 0
            while True:
                try:
                    name, value, _kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                result[name.lower()] = value
                index += 1
    except OSError:
        pass
    return result
