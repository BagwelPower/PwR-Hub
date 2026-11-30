"""Arayüz dili (Türkçe / English).

Metinler kodda Türkçe yazılır ve `tr()` ile işaretlenir; İngilizce karşılıkları
`pwrhub/locale/en.py` dosyasındadır. Karşılığı olmayan metin Türkçe kalır
(testler her metnin çevrildiğini denetler).

Modül düzeyindeki sabit metinler (filtre adları vb.) dil seçilmeden önce
yüklendiğinden `N_()` ile işaretlenir ve gösterilirken `tr()` ile çevrilir.

Dil uygulama açılırken bir kez seçilir; değiştirince yeniden başlatmak gerekir.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Dil seçimi veritabanında değil ayrı küçük bir dosyada tutulur: "zaten
# çalışıyor" gibi ilk mesajlar veritabanı açılmadan önce gösterilir.
FILE_NAME = "language.txt"
LANGUAGES = [("tr", "Türkçe"), ("en", "English")]
AUTO = "auto"

_catalog: dict[str, str] = {}
_language = "tr"


def tr(text: str) -> str:
    """Metnin seçili dildeki karşılığı."""
    return _catalog.get(text, text) if _catalog else text


def N_(text: str) -> str:
    """Metni çeviri için işaretler ama çevirmez (gösterirken `tr()` kullanılır)."""
    return text


def percent(value: float) -> str:
    """Yüzdeyi dile göre yazar: Türkçede "%50", İngilizcede "50%"."""
    number = round(value)
    return f"{number}%" if _language == "en" else f"%{number}"


def language() -> str:
    return _language


def system_language() -> str:
    """Windows'un görüntüleme dili Türkçeyse "tr", değilse "en"."""
    if sys.platform == "win32":
        try:
            import ctypes

            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "tr" if lang_id & 0x3FF == 0x1F else "en"
        except (OSError, AttributeError):
            return "tr"
    import locale

    code = (locale.getlocale()[0] or "").lower()
    return "en" if code and not code.startswith("tr") else "tr"


def resolve(setting: str) -> str:
    """Ayar değerinden ("auto", "tr", "en") kullanılacak dil."""
    codes = {code for code, _name in LANGUAGES}
    return setting if setting in codes else system_language()


def saved_setting(data_dir: Path) -> str:
    """Kullanıcının seçtiği dil ("auto", "tr" ya da "en")."""
    try:
        value = (Path(data_dir) / FILE_NAME).read_text(encoding="utf-8").strip()
    except OSError:
        return AUTO
    return value if value in {AUTO} | {code for code, _name in LANGUAGES} else AUTO


def startup_language(data_dir: Path, existing_user: bool) -> str:
    """Açılışta kullanılacak dil. Daha önce dil seçilmemişse yeni kullanıcıda
    Windows'un dili, eski sürümden gelen kullanıcıda Türkçe kullanılır (eski
    sürümler yalnızca Türkçeydi; güncelleme sonrası dil kendiliğinden değişmesin)."""
    if not (Path(data_dir) / FILE_NAME).is_file() and existing_user:
        try:
            save_setting(data_dir, "tr")
        except OSError:
            pass
        return "tr"
    return resolve(saved_setting(data_dir))


def save_setting(data_dir: Path, value: str) -> None:
    (Path(data_dir) / FILE_NAME).write_text(value, encoding="utf-8")


def set_language(code: str) -> None:
    global _language, _catalog
    _language = code if code in {c for c, _n in LANGUAGES} else "tr"
    if _language == "en":
        from pwrhub.locale.en import CATALOG

        _catalog = CATALOG
    else:
        _catalog = {}
