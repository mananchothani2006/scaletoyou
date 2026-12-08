"""Tests for Phase 3/4: SQLite settings persistence and static HUD serving."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from scaletoyou.api import create_app
from scaletoyou.persistence import SettingsStore


def test_sqlite_settings_store_roundtrip(tmp_path: Path) -> None:
    store = SettingsStore(db_path=tmp_path / "scaletoyou.db")

    default = store.get("abc123")
    assert default["delta_s"] == 0.0
    assert default["tuning_id"] == "standard_e"
    assert default["loop_a"] is None

    saved = store.upsert(
        "abc123",
        {
            "delta_s": -5.0,
            "tuning_id": "d_standard",
            "chords_csv": "Em, C, G, D",
            "loop_a": 12.5,
            "loop_b": 24.0,
            "tempo": 0.85,
            "rms_gate_db": -40.0,
        },
    )
    assert saved["delta_s"] == -5.0
    assert saved["tuning_id"] == "d_standard"
    assert saved["loop_a"] == 12.5
    assert saved["loop_b"] == 24.0
    assert saved["tempo"] == 0.85

    reloaded = store.get("abc123")
    assert reloaded["delta_s"] == -5.0
    assert reloaded["chords_csv"] == "Em, C, G, D"


def test_spa_static_serving_and_settings_endpoint(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    song_dir = cache_root / "deadbeef"
    song_dir.mkdir(parents=True)
    (song_dir / "metadata.json").write_text('{"song_hash":"deadbeef","source_filename":"x.wav"}')

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html><body>ScaleToYou HUD</body></html>")

    app = create_app(cache_root=cache_root, frontend_dist=dist)
    client = TestClient(app)

    # SPA root renders index.html
    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "ScaleToYou HUD" in root_resp.text

    # Settings PUT/GET persists via SQLite
    put_resp = client.put(
        "/api/songs/deadbeef/settings",
        json={"delta_s": -7, "tuning_id": "half_step_down", "tempo": 0.8},
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["delta_s"] == -7.0

    get_resp = client.get("/api/songs/deadbeef/settings")
    assert get_resp.status_code == 200
    assert get_resp.json()["tuning_id"] == "half_step_down"
    assert get_resp.json()["tempo"] == 0.8
