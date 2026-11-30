"""Windows'un "Program Ekle/Kaldır" kayıtlarını okur.

EA app ve Battle.net kendi oyun listelerini okunabilir bir dosyada tutmaz;
ama kurdukları her oyun için buraya bir kayıt yazarlar (ad, klasör, kaldırma
komutu). Hem 64 hem 32 bitlik kayıt görünümü taranır.
"""

from __future__ import annotations

from pwrhub import registry

UNINSTALL_KEYS = (
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
)


def entries() -> list[tuple[str, dict[str, object]]]:
    """Bütün kaldırma kayıtları: (anahtar adı, küçük harfli değerler)."""
    found: list[tuple[str, dict[str, object]]] = []
    seen: set[str] = set()
    for hive in (registry.HKLM, registry.HKCU):
        for base in UNINSTALL_KEYS:
            for name in registry.subkeys(hive, base):
                if name.lower() in seen:
                    continue
                data = registry.values(hive, f"{base}\\{name}")
                if data:
                    seen.add(name.lower())
                    found.append((name, data))
    return found


def text(data: dict[str, object], key: str) -> str:
    return str(data.get(key, "") or "").strip().strip('"').strip()
