"""Oynama geçmişini CSV dosyasına aktarır (Excel'de açılabilir)."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from pwrhub.db import Database
from pwrhub.i18n import N_, tr
from pwrhub.models import SOURCE_LABELS

HEADER = [N_("Oyun"), N_("Kaynak"), N_("Başlangıç"), N_("Bitiş"), N_("Süre (dakika)"), N_("Zorlanma notu")]


def _stamp(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M")


def write_sessions_csv(db: Database, path: str | Path) -> int:
    """Bütün oturumları yazar; yazılan satır sayısını döndürür.

    Türkçe Excel'in doğrudan açabilmesi için ayraç olarak noktalı virgül ve
    Türkçe harflerin bozulmaması için BOM'lu UTF-8 kullanılır.
    """
    rows = db.export_sessions()
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow([tr(title) for title in HEADER])
        for row in rows:
            writer.writerow([
                row["game"],
                tr(SOURCE_LABELS.get(row["source"], row["source"])),
                _stamp(row["started_at"]),
                _stamp(row["ended_at"]),
                round(row["duration_s"] / 60),
                "" if row["strain_score"] is None else row["strain_score"],
            ])
    return len(rows)
