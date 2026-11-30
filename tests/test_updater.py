"""Güncelleme denetimi: sürüm karşılaştırma, GitHub yanıtı, zamanlama."""

import io
import json
from datetime import datetime, timedelta

import pytest

from pwrhub import updater
from pwrhub.db import Database


@pytest.mark.parametrize("latest, current, newer", [
    ("v0.2.0", "0.1.0", True),
    ("v0.10.0", "0.9.9", True),
    ("v1.0", "0.9.0", True),
    ("v0.2.0", "0.2.0", False),
    ("0.1.9", "0.2.0", False),
    ("v0.3.0-beta", "0.2.0", True),
])
def test_version_comparison(latest, current, newer):
    assert updater.is_newer(latest, current) is newer


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_fetch_latest_reads_tag_and_sends_no_user_data(monkeypatch):
    seen = []

    def fake_urlopen(request, timeout):
        seen.append(request)
        return FakeResponse(json.dumps({"tag_name": "v0.3.0", "assets": []}).encode())

    monkeypatch.setattr(updater.urllib.request, "urlopen", fake_urlopen)
    assert updater.fetch_latest() == "v0.3.0"
    request = seen[0]
    assert request.full_url == updater.RELEASES_API and request.data is None
    assert set(h.lower() for h in request.headers) == {"accept", "user-agent"}


def test_fetch_latest_survives_network_errors(monkeypatch):
    def offline(request, timeout):
        raise OSError("ağ yok")

    monkeypatch.setattr(updater.urllib.request, "urlopen", offline)
    assert updater.fetch_latest() is None
    monkeypatch.setattr(updater.urllib.request, "urlopen", lambda r, timeout: FakeResponse(b"<html>"))
    assert updater.fetch_latest() is None


def test_check_schedule(tmp_path):
    db = Database(tmp_path / "u.db")
    now = datetime(2026, 11, 20, 12, 0)
    assert updater.enabled(db) and updater.is_due(db, now)          # varsayılan açık
    updater.mark_checked(db, now)
    assert not updater.is_due(db, now + timedelta(hours=5))
    assert updater.is_due(db, now + timedelta(hours=6))
    updater.set_enabled(db, False)
    assert not updater.is_due(db, now + timedelta(days=3))           # kullanıcı kapattı
    db.set_setting(updater.KEY_ENABLED, "1")
    assert updater.enabled(db)
    db.close()


def test_tray_notification_once_per_version(tmp_path):
    db = Database(tmp_path / "n.db")
    assert updater.should_notify(db, "v1.2.0")
    assert not updater.should_notify(db, "v1.2.0")                    # aynı sürüm için bir kez
    assert updater.should_notify(db, "v1.3.0")
    assert updater.release_page("v1.3.0").endswith("/releases/tag/v1.3.0")
    assert updater.release_page("") == updater.RELEASES_PAGE
    db.close()
