"""Tests for Phase 2: Harmony analysis, Guitar transposition, Calibration, and FastAPI."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from scaletoyou.api import create_app
from scaletoyou.calibration import calibrate_comfort_shift, shift_midi_curve
from scaletoyou.guitar import compute_guitar_transposition, transpose_chord
from scaletoyou.harmony import analyze_interval, snap_to_consonant
from scaletoyou.ingest import ingest_song


def _write_tone_wav(path: Path, freq_hz: float, duration_sec: float = 2.0, sr: int = 22050) -> None:
    t = np.linspace(0.0, duration_sec, int(sr * duration_sec), endpoint=False)
    y = 0.5 * np.sin(2 * np.pi * freq_hz * t) + 0.15 * np.sin(2 * np.pi * 2 * freq_hz * t)
    sf.write(str(path), y.astype(np.float32), sr)


def _seed_cached_song(tmp_path: Path, freq_hz: float = 440.0) -> tuple[Path, str]:
    """Create a cached Phase 1 song with a mocked separator."""
    song_path = tmp_path / "orig_song.wav"
    _write_tone_wav(song_path, freq_hz=freq_hz, duration_sec=2.5)
    cache_root = tmp_path / "cache"

    # Monkeypatch-free: call separator mock by pre-writing via ingest helper?
    # Let's invoke ingest_song with a tiny wrapper
    import scaletoyou.ingest as ingest_mod

    orig_sep = ingest_mod.separate_vocals_and_instrumental
    try:
        def _fake_sep(src: Path, out_dir: Path, **kwargs):
            v = out_dir / "vocals.wav"
            inst = out_dir / "instrumental.wav"
            v.write_bytes(src.read_bytes())
            inst.write_bytes(src.read_bytes())
            return v, inst

        ingest_mod.separate_vocals_and_instrumental = _fake_sep
        res = ingest_song(song_path, cache_root=cache_root)
    finally:
        ingest_mod.separate_vocals_and_instrumental = orig_sep

    return cache_root, res.song_hash


def test_harmony_analysis_and_snapping() -> None:
    h0 = analyze_interval(0)
    assert h0.compatibility == "zero_clash"
    assert h0.nearest_consonant_shift == 0

    h_oct = analyze_interval(-12)
    assert h_oct.compatibility == "zero_clash"
    assert "Octave" in h_oct.interval_name

    h_p4 = analyze_interval(-5)
    assert h_p4.compatibility == "consonant_harmony"
    assert "Perfect 4th" in h_p4.interval_name

    h_p5 = analyze_interval(-7)
    assert h_p5.compatibility == "consonant_harmony"
    assert "Perfect 5th" in h_p5.interval_name

    h_custom = analyze_interval(-4.3)
    assert h_custom.compatibility == "custom_offset"
    assert h_custom.is_fractional is True
    assert snap_to_consonant(-4.3) == -5
    assert snap_to_consonant(-6.2) == -7
    assert snap_to_consonant(-10.0) == -12


def test_guitar_transposition_and_capo() -> None:
    # Blueprint example: -3 semitones on Standard E -> Am->F#m, F->D, C->A, G->E
    plan = compute_guitar_transposition(
        -3,
        tuning_id="standard_e",
        chords=["Am", "F", "C", "G", "G/B"],
        prefer_flats=False,
    )
    chart = {row["original"]: row["transposed"] for row in plan.chord_chart}
    assert chart == {
        "Am": "F#m",
        "F": "D",
        "C": "A",
        "G": "E",
        "G/B": "E/G#",
    }
    assert plan.capo_fret_for_original_shapes == 9
    assert plan.recommended_mode == "no_capo_transpose"

    # -5 semitones on Standard E -> Capo Fret 7 (comfortable)
    plan_p4 = compute_guitar_transposition(-5, tuning_id="standard_e")
    assert plan_p4.capo_fret_for_original_shapes == 7
    assert plan_p4.recommended_mode == "capo"

    # Whole-step down (D-Standard, offset -2) with vocal shift -2 -> No Capo, original shapes!
    plan_d = compute_guitar_transposition(-2, tuning_id="d_standard")
    assert plan_d.capo_fret_for_original_shapes == 0
    assert plan_d.no_capo_chord_shift == 0
    assert plan_d.recommended_mode == "original"

    # D-Standard with vocal shift -3 -> only -1 semitone chord transpose needed
    plan_d3 = compute_guitar_transposition(-3, tuning_id="d_standard")
    assert plan_d3.no_capo_chord_shift == -1

    assert transpose_chord("Cmaj7", 2) == "Dmaj7"
    assert transpose_chord("Bb", -2, prefer_flats=True) == "Ab"


def test_shift_midi_curve_preserves_unvoiced_gaps() -> None:
    shifted = shift_midi_curve([69.0, None, 72.5, float("nan")], -5.0)
    assert shifted == [64.0, None, 67.5, None]


def test_comfort_pitch_calibration_end_to_end(tmp_path: Path) -> None:
    # Original song vocal at A4 (440 Hz -> MIDI 69)
    cache_root, song_hash = _seed_cached_song(tmp_path, freq_hz=440.0)

    # User sings at E4 (329.63 Hz -> MIDI 64), which is -5 semitones (Perfect 4th down)
    user_wav = tmp_path / "user_hum.wav"
    _write_tone_wav(user_wav, freq_hz=329.63, duration_sec=2.0)

    result = calibrate_comfort_shift(
        cache_root / song_hash,
        user_wav,
        tuning_id="standard_e",
        chords=["Am", "F", "C", "G"],
    )

    assert result["recommended_delta_s"] == -5
    assert abs(result["exact_delta_s"] - (-5.0)) < 0.35
    assert result["harmony"]["compatibility"] == "consonant_harmony"
    assert result["guitar"]["capo_fret_for_original_shapes"] == 7


def test_fastapi_phase2_endpoints(tmp_path: Path) -> None:
    cache_root, song_hash = _seed_cached_song(tmp_path, freq_hz=440.0)
    user_wav = tmp_path / "user_hum.wav"
    _write_tone_wav(user_wav, freq_hz=220.0, duration_sec=2.0)  # A3 = -12 semitones (Octave down)

    app = create_app(cache_root=cache_root)
    client = TestClient(app)

    assert client.get("/api/health").status_code == 200

    songs_resp = client.get("/api/songs")
    assert songs_resp.status_code == 200
    assert len(songs_resp.json()["songs"]) == 1

    curve_resp = client.get(f"/api/songs/{song_hash}/pitch-curve?delta_s=-5")
    assert curve_resp.status_code == 200
    curve_data = curve_resp.json()
    assert curve_data["delta_s"] == -5.0
    assert curve_data["harmony"]["compatibility"] == "consonant_harmony"
    # Verify non-null shifted values are original - 5
    for orig, shifted in zip(curve_data["original_midi"], curve_data["shifted_midi"]):
        if orig is None:
            assert shifted is None
        else:
            assert abs((shifted - orig) - (-5.0)) < 0.01

    # Calibrate via multipart upload
    with user_wav.open("rb") as f:
        cal_resp = client.post(
            f"/api/songs/{song_hash}/calibrate",
            files={"audio": ("user_hum.wav", f, "audio/wav")},
            data={"tuning_id": "standard_e", "chords_csv": "Am,F,C,G"},
        )
    assert cal_resp.status_code == 200
    cal_data = cal_resp.json()
    assert cal_data["recommended_delta_s"] == -12
    assert cal_data["harmony"]["compatibility"] == "zero_clash"

    # Harmony snap & guitar transpose endpoints
    snap_resp = client.get("/api/harmony/snap?delta_s=-4")
    assert snap_resp.status_code == 200
    assert snap_resp.json()["snapped_delta_s"] == -5

    gtr_resp = client.post(
        "/api/guitar/transpose",
        json={"delta_s": -3, "tuning_id": "standard_e", "chords": ["Am", "F", "C", "G"]},
    )
    assert gtr_resp.status_code == 200
    assert gtr_resp.json()["no_capo_chord_shift"] == -3
