"""Tests for Phase 1: MIDI conversion, smoothing, pyin extraction, and caching."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import soundfile as sf

from scaletoyou.ingest import hash_file_sha256, ingest_song
from scaletoyou.pitch import (
    bridge_short_gaps,
    extract_vocal_pitch_curve,
    hz_to_midi,
    midi_to_hz,
    midi_to_note_name,
    smooth_midi_contour,
)


def _synth_vocal_clip(path: Path, sr: int = 22050) -> None:
    """Generate a 3-second synthetic vocal melody: A4 (440Hz), silence, C5 (523.25Hz)."""
    t_note = np.linspace(0.0, 1.0, sr, endpoint=False)
    # Add light harmonic overtones so pyin treats it as a clean voiced tone
    a4 = 0.6 * np.sin(2 * np.pi * 440.0 * t_note) + 0.2 * np.sin(2 * np.pi * 880.0 * t_note)
    silence = np.zeros(sr, dtype=np.float64)
    c5 = 0.6 * np.sin(2 * np.pi * 523.25 * t_note) + 0.2 * np.sin(2 * np.pi * 1046.5 * t_note)
    audio = np.concatenate([a4, silence, c5]).astype(np.float32)
    sf.write(str(path), audio, sr)


def test_hz_midi_roundtrip() -> None:
    freqs = np.array([220.0, 440.0, 880.0, 0.0, np.nan])
    midi = hz_to_midi(freqs)
    assert np.isclose(midi[0], 57.0)
    assert np.isclose(midi[1], 69.0)
    assert np.isclose(midi[2], 81.0)
    assert np.isnan(midi[3])
    assert np.isnan(midi[4])

    back = midi_to_hz(midi[:3])
    assert np.allclose(back, [220.0, 440.0, 880.0])
    assert midi_to_note_name(69.0) == "A4"
    assert midi_to_note_name(60.0) == "C4"


def test_smooth_midi_contour_removes_octave_jump_and_preserves_gaps() -> None:
    # A4 (69) with a single-frame +12 octave glitch, then NaN gap, then C5 (72)
    raw = np.array([69.0, 69.0, 69.0, 81.0, 69.0, 69.0, np.nan, np.nan, 72.0, 72.0, 72.0])
    smoothed = smooth_midi_contour(raw, window_size=5)
    assert np.allclose(smoothed[:6], 69.0)
    assert np.isnan(smoothed[6]) and np.isnan(smoothed[7])
    assert np.allclose(smoothed[8:], 72.0)


def test_bridge_short_gaps_connects_brief_dropouts_only() -> None:
    # Brief 2-frame dropout inside same note -> bridged
    raw = np.array([64.0, 64.0, np.nan, np.nan, 64.5, 64.5])
    bridged = bridge_short_gaps(raw, max_gap_frames=5, max_semitone_jump=3.5)
    assert np.all(np.isfinite(bridged))
    assert abs(bridged[2] - 64.1667) < 0.05

    # Long pause (> max_gap_frames) -> stays NaN
    long_gap = np.array([64.0, np.nan, np.nan, np.nan, np.nan, 64.0])
    out = bridge_short_gaps(long_gap, max_gap_frames=2, max_semitone_jump=3.5)
    assert np.all(np.isnan(out[1:5]))


def test_extract_vocal_pitch_curve_on_synthetic_melody(tmp_path: Path) -> None:
    wav_path = tmp_path / "vocals.wav"
    _synth_vocal_clip(wav_path)

    curve = extract_vocal_pitch_curve(wav_path)
    assert len(curve.timestamps) == len(curve.midi_smoothed)
    assert curve.sample_rate == 22050

    # First segment (~0.2s–0.8s) should track A4 (MIDI 69)
    seg1_mask = (curve.timestamps >= 0.2) & (curve.timestamps <= 0.8)
    seg1_valid = curve.midi_smoothed[seg1_mask]
    seg1_valid = seg1_valid[np.isfinite(seg1_valid)]
    assert len(seg1_valid) > 10
    assert abs(float(np.median(seg1_valid)) - 69.0) < 0.25

    # Middle silence (~1.2s–1.8s) should be unvoiced (NaN)
    gap_mask = (curve.timestamps >= 1.2) & (curve.timestamps <= 1.8)
    assert np.all(np.isnan(curve.midi_smoothed[gap_mask]))

    # Third segment (~2.2s–2.8s) should track C5 (MIDI 72)
    seg3_mask = (curve.timestamps >= 2.2) & (curve.timestamps <= 2.8)
    seg3_valid = curve.midi_smoothed[seg3_mask]
    seg3_valid = seg3_valid[np.isfinite(seg3_valid)]
    assert len(seg3_valid) > 10
    assert abs(float(np.median(seg3_valid)) - 72.0) < 0.25

    # Verify serialization
    npz_path = tmp_path / "pitch_curve.npz"
    json_path = tmp_path / "pitch_curve.json"
    curve.save_npz(npz_path)
    curve.save_json(json_path)

    loaded_npz = np.load(npz_path)
    assert "midi_smoothed" in loaded_npz
    loaded_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded_json["stats"]["voiced_frames"] > 0
    assert len(loaded_json["midi"]) == len(loaded_json["timestamps"])


def test_ingest_song_caching_with_mocked_separator(tmp_path: Path, monkeypatch) -> None:
    song_path = tmp_path / "demo_song.wav"
    _synth_vocal_clip(song_path)
    cache_root = tmp_path / "cache"

    calls = {"count": 0}

    def fake_separate(src: Path, out_dir: Path, **kwargs):
        calls["count"] += 1
        vocals = out_dir / "vocals.wav"
        inst = out_dir / "instrumental.wav"
        vocals.write_bytes(src.read_bytes())
        inst.write_bytes(src.read_bytes())
        return vocals, inst

    monkeypatch.setattr("scaletoyou.ingest.separate_vocals_and_instrumental", fake_separate)

    first = ingest_song(song_path, cache_root=cache_root)
    assert not first.cache_hit
    assert calls["count"] == 1
    assert first.song_hash == hash_file_sha256(song_path)[:16]
    assert first.vocals_path.is_file()
    assert first.instrumental_path.is_file()
    assert first.pitch_curve_json.is_file()
    assert first.pitch_curve_npz.is_file()
    assert first.metadata_path.is_file()

    # Second run should hit cache without re-running separation
    second = ingest_song(song_path, cache_root=cache_root)
    assert second.cache_hit
    assert calls["count"] == 1
