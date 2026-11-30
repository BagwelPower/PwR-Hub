"""tr() ve N_() ile işaretlenmiş bütün metinleri listeler (çeviri denetimi için)."""

import ast
import pathlib
import string


def marked_strings(root: str = "pwrhub") -> dict[str, list[str]]:
    """Metin -> geçtiği yerler (dosya:satır)."""
    found: dict[str, list[str]] = {}
    for path in sorted(pathlib.Path(root).rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in ("tr", "N_") and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                found.setdefault(node.args[0].value, []).append(f"{path}:{node.lineno}")
    return found


def placeholders(text: str) -> set[str]:
    return {name for _lit, name, _spec, _conv in string.Formatter().parse(text) if name is not None}


if __name__ == "__main__":
    for text, places in marked_strings().items():
        print(repr(text), "#", places[0])
