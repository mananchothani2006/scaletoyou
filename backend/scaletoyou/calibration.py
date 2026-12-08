"""Phase 2: Comfort-Pitch Calibration & Visual Pitch-Curve Shifting.

Computes delta_s = round(MIDI_user - MIDI_orig) from a short user vocal
recording against the original song's vocal contour, and applies delta_s
exclusively to the visual target curve (never pitch-shifting instrumental.wav).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import librosa
import numpy as np
from scipy.signal import butter, sosfilt

from scaletoyou.config import (
    MEDIAN_SMOOTH_WINDOW,
    PYIN_FMAX_HZ,
    PYIN_FMIN_HZ,
    PYIN_FRAME_LENGTH,
    PYIN_HOP_LENGTH,
    VOICED_PROB_THRESHOLD,
)
from scaletoyou.guitar import compute_guitar_transposition
from scaletoyou.harmony import analyze_interval
from scaletoyou.pitch import hz_to_midi, midi_to_note_name, smooth_midi_contour


def bandpass_vocal_audio(
    samples: np.ndarray,
    sample_rate: int,
    *,
    low_hz: float = 80.0,
    high_hz: float = 1000.0,
    order: int = 4,
) -> np.ndarray:
    """Apply an 80–1000 Hz vocal bandpass filter to reduce room/rumble bleed."""
    nyquist = 0.5 * sample_rate
    low = max(low_hz / nyquist, 1e-4)
    high = min(high_hz / nyquist, 0.99)
    if low >= high:
        return samples.astype(np.float64, copy=False)
    sos = butter(order, [low, high], btype="bandpass", output="sos")
    return sosfilt(sos, samples.astype(np.float64, copy=False))


def shift_midi_curve(midi_values: np.ndarray | list[float | None], delta_s: float) -> list[float | None]:
    """Shift ONLY the visual pitch curve by `delta_s` semitones; preserve unvoiced gaps."""
    out: list[float | None] = []
    for val in midi_values:
        if val is None or (isinstance(val, float) and not np.isfinite(val)):
            out.append(None)
        else:
            out.append(round(float(val) + float(delta_s), 3))
    return out


def find_opening_phrase_window(
    timestamps: np.ndarray,
    midi_curve: np.ndarray,
    *,
    window_sec: float = 10.0,
) -> tuple[float, float]:
    """Locate the opening voiced vocal phrase `[start_sec, end_sec]`."""
    valid_idx = np.where(np.isfinite(midi_curve))[0]
    if len(valid_idx) == 0:
        end = float(timestamps[-1]) if len(timestamps) > 0 else window_sec
        return 0.0, min(window_sec, end)

    start_sec = float(timestamps[valid_idx[0]])
    max_t = float(timestamps[-1])
    end_sec = min(start_sec + window_sec, max_t)
    return round(start_sec, 3), round(end_sec, 3)


def compute_segment_median_midi(
    timestamps: np.ndarray,
    midi_curve: np.ndarray,
    *,
    start_sec: float | None = None,
    end_sec: float | None = None,
) -> tuple[float, float, float, int]:
    """Return `(median_midi, used_start_sec, used_end_sec, voiced_frames)` for a song segment."""
    if start_sec is None or end_sec is None:
        auto_start, auto_end = find_opening_phrase_window(timestamps, midi_curve)
        start_sec = auto_start if start_sec is None else start_sec
        end_sec = auto_end if end_sec is None else end_sec

    mask = (timestamps >= start_sec) & (timestamps <= end_sec) & np.isfinite(midi_curve)
    valid = midi_curve[mask]
    if len(valid) == 0:
        # Fallback to full song voiced frames if requested window had no vocals
        valid = midi_curve[np.isfinite(midi_curve)]
        if len(valid) == 0:
            raise ValueError("Original song pitch curve has no voiced vocal frames.")

    return float(np.median(valid)), float(start_sec), float(end_sec), int(len(valid))


@dataclass(frozen=True)
class UserVocalStats:
    median_midi: float
    median_note: str
    p10_midi: float
    p90_midi: float
    voiced_frames: int
    total_frames: int
    voiced_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_user_comfort_pitch(
    samples: np.ndarray,
    sample_rate: int,
    *,
    rms_gate_db: float = -45.0,
    voiced_prob_threshold: float = VOICED_PROB_THRESHOLD,
) -> UserVocalStats:
    """Extract the user's median comfort pitch from a short mic recording."""
    if samples.ndim > 1:
        samples = np.mean(samples, axis=1)
    samples = samples.astype(np.float64, copy=False)

    if len(samples) < PYIN_FRAME_LENGTH:
        raise ValueError("Recording is too short for pitch calibration (need >= 0.1s).")

    # Bandpass filter (80–1000 Hz) to strip room rumble / high-frequency hiss
    filtered = bandpass_vocal_audio(samples, sample_rate, low_hz=80.0, high_hz=1000.0)

    # Frame-level RMS gate to ignore silence / quiet room noise
    rms = librosa.feature.rms(
        y=filtered,
        frame_length=PYIN_FRAME_LENGTH,
        hop_length=PYIN_HOP_LENGTH,
    )[0]
    rms_threshold = 10.0 ** (rms_gate_db / 20.0)

    f0_hz, voiced_flag, voiced_probs = librosa.pyin(
        filtered,
        fmin=PYIN_FMIN_HZ,
        fmax=PYIN_FMAX_HZ,
        sr=sample_rate,
        frame_length=PYIN_FRAME_LENGTH,
        hop_length=PYIN_HOP_LENGTH,
    )

    n = min(len(f0_hz), len(rms))
    keep = (
        np.asarray(voiced_flag[:n], dtype=bool)
        & (np.asarray(voiced_probs[:n], dtype=np.float64) >= voiced_prob_threshold)
        & (rms[:n] >= rms_threshold)
        & np.isfinite(f0_hz[:n])
        & (f0_hz[:n] > 0.0)
    )

    midi_raw = hz_to_midi(np.where(keep, f0_hz[:n], np.nan))
    midi_smoothed = smooth_midi_contour(midi_raw, window_size=MEDIAN_SMOOTH_WINDOW)
    valid = midi_smoothed[np.isfinite(midi_smoothed)]

    if len(valid) == 0:
        raise ValueError(
            "No clear voiced singing detected in recording. "
            "Try singing/humming closer to the microphone."
        )

    median_midi = float(np.median(valid))
    return UserVocalStats(
        median_midi=round(median_midi, 3),
        median_note=midi_to_note_name(median_midi),
        p10_midi=round(float(np.percentile(valid, 10)), 3),
        p90_midi=round(float(np.percentile(valid, 90)), 3),
        voiced_frames=int(len(valid)),
        total_frames=int(n),
        voiced_ratio=round(len(valid) / max(n, 1), 4),
    )


def load_cached_pitch_curve(cache_dir: Path) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Load `(timestamps, midi_smoothed, raw_json)` from a Phase 1 song cache directory."""
    npz_path = cache_dir / "pitch_curve.npz"
    json_path = cache_dir / "pitch_curve.json"
    if not npz_path.is_file() or not json_path.is_file():
        raise FileNotFoundError(f"Missing Phase 1 pitch curve artifacts in {cache_dir}")

    npz = np.load(npz_path)
    timestamps = np.asarray(npz["timestamps"], dtype=np.float64)
    midi_smoothed = np.asarray(npz["midi_smoothed"], dtype=np.float64)
    raw_json = json.loads(json_path.read_text(encoding="utf-8"))
    return timestamps, midi_smoothed, raw_json


def calibrate_comfort_shift(
    cache_dir: Path,
    user_audio_path: Path,
    *,
    start_sec: float | None = None,
    end_sec: float | None = None,
    tuning_id: str = "standard_e",
    chords: list[str] | None = None,
) -> dict[str, Any]:
    """Calibrate delta_s from a user audio file against a cached song's vocal contour."""
    timestamps, orig_midi, _ = load_cached_pitch_curve(cache_dir)
    orig_median, used_start, used_end, orig_voiced = compute_segment_median_midi(
        timestamps, orig_midi, start_sec=start_sec, end_sec=end_sec
    )

    y_user, sr_user = librosa.load(str(user_audio_path), sr=None, mono=True)
    user_stats = extract_user_comfort_pitch(y_user, int(sr_user))

    exact_delta = round(user_stats.median_midi - orig_median, 3)
    recommended_delta = int(round(exact_delta))

    harmonic = analyze_interval(recommended_delta)
    guitar_plan = compute_guitar_transposition(
        recommended_delta,
        tuning_id=tuning_id,
        chords=chords,
    )

    return {
        "segment": {
            "start_sec": round(used_start, 3),
            "end_sec": round(used_end, 3),
            "orig_median_midi": round(orig_median, 3),
            "orig_median_note": midi_to_note_name(orig_median),
            "orig_voiced_frames": orig_voiced,
        },
        "user_vocal": user_stats.to_dict(),
        "exact_delta_s": exact_delta,
        "recommended_delta_s": recommended_delta,
        "harmony": harmonic.to_dict(),
        "guitar": guitar_plan.to_dict(),
    }
