"""Çeviri denetimi: her işaretli metnin İngilizcesi var ve yer tutucular aynı."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from i18n_strings import marked_strings, placeholders  # noqa: E402

from pwrhub import i18n  # noqa: E402
from pwrhub.locale.en import CATALOG  # noqa: E402


def test_every_marked_text_has_an_english_translation():
    missing = [f"{places[0]}: {text!r}" for text, places in marked_strings().items() if text not in CATALOG]
    assert not missing, "Çevirisi eksik metinler:\n" + "\n".join(missing)


def test_placeholders_match():
    wrong = [text for text, english in CATALOG.items() if placeholders(text) != placeholders(english)]
    assert not wrong, wrong


def test_no_unused_translations():
    unused = sorted(set(CATALOG) - set(marked_strings()))
    assert not unused, unused


def test_switching_language():
    try:
        i18n.set_language("en")
        assert i18n.tr("Kütüphane") == "Library" and i18n.tr("bilinmeyen metin") == "bilinmeyen metin"
        assert i18n.language() == "en"
    finally:
        i18n.set_language("tr")
    assert i18n.tr("Kütüphane") == "Kütüphane"
    assert i18n.resolve("en") == "en" and i18n.resolve("tr") == "tr"
    assert i18n.resolve("auto") in ("tr", "en")


# Kullanıcıya gösterilmeyen (günlük, dosya adı, iç hata) Türkçe metinler.
INTERNAL = {
    "yedek", "pwrhub-bozuk-", "GPU sayaçları bulunamadı", "Ekran kartı listesi alınamadı",
    "Ekran kartı sıcaklık bildirmiyor", "Oyun", "Ubisoft oyunu ", "/var/lib", "sistem-bilgisi",
    "PwRHub-oynama-gecmisi-", "Güncelleme tamamlanamadı; bu kopya açılıyor", "Güncelleme denemesi başarısız", "surum-denetimi", "guncelleme-indirme", "Dosya eksik bitiyor", "Beklenmeyen '}'",
}


def test_no_untranslated_turkish_strings_in_code():
    import ast
    import re

    def words(text):
        return {w.lower() for w in re.findall(r"[A-Za-zçğıöşüÇĞİÖŞÜ]{3,}", re.sub(r"<[^>]+>|\{[^}]*\}", " ", text))}

    vocabulary = set().union(*(words(k) for k in CATALOG)) - set().union(*(words(v) for v in CATALOG.values()))
    root = Path(__file__).resolve().parent.parent / "pwrhub"
    found = []
    for path in sorted(root.rglob("*.py")):
        if path.parent.name == "locale" or path.name == "db.py":   # db.py: yalnızca SQL ve günlük
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        docs = {n.body[0].value for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
                and isinstance(n.body[0], ast.Expr)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str) or node in docs:
                continue
            if node.value in INTERNAL or not words(node.value) & vocabulary:
                continue
            inside, current = False, node
            while current in parents and not inside:
                current = parents[current]
                if isinstance(current, ast.Call):
                    func = current.func
                    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
                    owner = func.value.id if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) else ""
                    inside = name in ("tr", "N_") or owner in ("log", "logging")
            if not inside:
                found.append(f"{path.relative_to(root.parent)}:{node.lineno}: {node.value[:70]!r}")
    assert not found, "tr() ile işaretlenmemiş Türkçe metinler:\n" + "\n".join(found)


def test_existing_users_keep_turkish(tmp_path, monkeypatch):
    monkeypatch.setattr(i18n, "system_language", lambda: "en")
    assert i18n.startup_language(tmp_path, existing_user=True) == "tr"     # eski sürümden gelen
    assert i18n.saved_setting(tmp_path) == "tr"
    fresh = tmp_path / "yeni"
    fresh.mkdir()
    assert i18n.startup_language(fresh, existing_user=False) == "en"      # yeni kullanıcı: Windows dili
    i18n.save_setting(fresh, "auto")
    assert i18n.startup_language(fresh, existing_user=True) == "en"       # bilerek "Windows diliyle aynı"
    (fresh / i18n.FILE_NAME).write_text("bozuk", encoding="utf-8")
    assert i18n.saved_setting(fresh) == "auto"
