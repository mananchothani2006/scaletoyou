"""Tests for Multi-User Vocal Profiles, Auto Chord Detection, and Capo Open-Shape Optimizer."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from scaletoyou.api import create_app
from scaletoyou.chords import extract_chords_from_audio
from scaletoyou.guitar import compute_guitar_transposition
from scaletoyou.ingest import ingest_song
from scaletoyou.persistence import SettingsStore


def _synth_triad(freqs_hz: list[float], duration_sec: float = 2.0, sr: int = 22050) -> np.ndarray:
    t = np.linspace(0.0, duration_sec, int(sr * duration_sec), endpoint=False)
    sig = np.zeros_like(t)
    for f in freqs_hz:
        sig += 0.3 * np.sin(2 * np.pi * f * t) + 0.1 * np.sin(2 * np.pi * 2 * f * t)
    return sig.astype(np.float32)


def test_easiest_capo_open_shape_optimizer() -> None:
    # Original Am, F, C, G shifted -3 semitones on Standard E -> sounding F#m, D, A, E
    # With Capo Fret 2, shapes become Em, C, G, D -> 4/4 easy open shapes!
    plan = compute_guitar_transposition(
        -3,
        tuning_id="standard_e",
        chords=["Am", "F", "C", "G"],
        prefer_flats=False,
    )
    easiest = plan.easiest_capo
    assert easiest["capo_fret"] == 2
    assert easiest["open_chord_count"] == 4
    assert easiest["total_chords"] == 4
    shapes = [r["shape"] for r in easiest["chord_chart"]]
    assert shapes == ["Em", "C", "G", "D"]


def test_auto_chord_detection_on_synthetic_triads(tmp_path: Path) -> None:
    # 2s of C major (C4, E4, G4) followed by 2s of A minor (A3, C4, E4)
    c_maj = _synth_triad([261.63, 329.63, 392.00], duration_sec=2.0)
    a_min = _synth_triad([220.00, 261.63, 329.63], duration_sec=2.0)
    wav_path = tmp_path / "instrumental.wav"
    sf.write(str(wav_path), np.concatenate([c_maj, a_min]), 22050)

    res = extract_chords_from_audio(wav_path)
    assert "C" in res["unique_chords"]
    assert "Am" in res["unique_chords"]
    assert len(res["timeline"]) >= 2


def test_multi_user_profiles_and_song_auto_match(tmp_path: Path) -> None:
    store = SettingsStore(db_path=tmp_path / "scaletoyou.db")

    p1 = store.create_profile(name="Manan", median_midi=52.0, p10_midi=48.0, p90_midi=56.0)
    p2 = store.create_profile(name="Aditi", median_midi=64.0, p10_midi=60.0, p90_midi=68.0)

    profiles = store.list_profiles()
    assert len(profiles) == 2
    assert store.get_active_profile()["id"] == p2["id"]

    # Switch back to Manan
    store.set_active_profile(p1["id"])
    assert store.get_active_profile()["id"] == p1["id"]

    # Delete Manan -> Aditi automatically becomes active
    assert store.delete_profile(p1["id"]) is True
    assert store.get_active_profile()["id"] == p2["id"]


def test_profile_and_chords_fastapi_endpoints(tmp_path: Path) -> None:
    # Seed a cached song (vocal at A4 = MIDI 69, instrumental = C major triad)
    song_path = tmp_path / "song.wav"
    vocal = _synth_triad([440.0], duration_sec=2.0)
    inst = _synth_triad([261.63, 329.63, 392.00], duration_sec=2.0)
    sf.write(str(song_path), vocal, 22050)
    cache_root = tmp_path / "cache"

    import scaletoyou.ingest as ingest_mod

    orig_sep = ingest_mod.separate_vocals_and_instrumental
    try:
        def _fake_sep(src: Path, out_dir: Path, **kwargs):
            v = out_dir / "vocals.wav"
            i = out_dir / "instrumental.wav"
            sf.write(str(v), vocal, 22050)
            sf.write(str(i), inst, 22050)
            return v, i

        ingest_mod.separate_vocals_and_instrumental = _fake_sep
        ingested = ingest_song(song_path, cache_root=cache_root)
    finally:
        ingest_mod.separate_vocals_and_instrumental = orig_sep

    app = create_app(cache_root=cache_root)
    client = TestClient(app)

    # Create two profiles with different comfort ranges
    p_baritone = client.post(
        "/api/profiles",
        json={"name": "Manan", "median_midi": 57.0, "low_midi": 50.0, "high_midi": 64.0},
    ).json()
    p_alto = client.post(
        "/api/profiles",
        json={"name": "Friend", "median_midi": 64.0, "low_midi": 58.0, "high_midi": 72.0},
    ).json()

    # For Friend (median 64) vs song (median 69) -> auto_delta_s = -5
    song_for_friend = client.get(
        f"/api/songs/{ingested.song_hash}?profile_id={p_alto['id']}"
    ).json()
    assert song_for_friend["profile_match"]["auto_delta_s"] == -5

    # For Manan (median 57) vs song (median 69) -> auto_delta_s = -12
    song_for_manan = client.get(
        f"/api/songs/{ingested.song_hash}?profile_id={p_baritone['id']}"
    ).json()
    assert song_for_manan["profile_match"]["auto_delta_s"] == -12

    # Auto-detect chords endpoint
    chords_resp = client.get(f"/api/songs/{ingested.song_hash}/chords")
    assert chords_resp.status_code == 200
    assert "C" in chords_resp.json()["unique_chords"]
