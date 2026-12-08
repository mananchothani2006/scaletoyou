"""Vocal fundamental frequency (f0) extraction and MIDI pitch-contour processing."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import librosa
import numpy as np
from scipy.ndimage import median_filter

from scaletoyou.config import (
    MAX_GAP_BRIDGE_FRAMES,
    MAX_GAP_BRIDGE_SEMITONES,
    MEDIAN_SMOOTH_WINDOW,
    PITCH_EXTRACTOR_VERSION,
    PYIN_ANALYSIS_SR,
    PYIN_FMAX_HZ,
    PYIN_FMIN_HZ,
    PYIN_FRAME_LENGTH,
    PYIN_HOP_LENGTH,
    VOCAL_RMS_GATE_DB,
    VOICED_PROB_THRESHOLD,
)

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def hz_to_midi(f0_hz: np.ndarray | float) -> np.ndarray:
    """Convert frequency in Hz to continuous MIDI note numbers.

    Uses the logarithmic pitch scale:
        MIDI = 69 + 12 * log2(f0 / 440)

    Non-positive or NaN frequencies map to NaN.
    """
    arr = np.asarray(f0_hz, dtype=np.float64)
    out = np.full(arr.shape, np.nan, dtype=np.float64)
    valid = np.isfinite(arr) & (arr > 0.0)
    out[valid] = 69.0 + 12.0 * np.log2(arr[valid] / 440.0)
    return out


def midi_to_hz(midi: np.ndarray | float) -> np.ndarray:
    """Convert continuous MIDI note numbers to frequency in Hz."""
    arr = np.asarray(midi, dtype=np.float64)
    out = np.full(arr.shape, np.nan, dtype=np.float64)
    valid = np.isfinite(arr)
    out[valid] = 440.0 * np.power(2.0, (arr[valid] - 69.0) / 12.0)
    return out


def midi_to_note_name(midi: float) -> str:
    """Format a MIDI note number as a nearest pitch class + octave (e.g. 'A4')."""
    if not np.isfinite(midi):
        return "N/A"
    rounded = int(round(midi))
    note = NOTE_NAMES[rounded % 12]
    octave = (rounded // 12) - 1
    return f"{note}{octave}"


def bridge_short_gaps(
    midi_values: np.ndarray,
    *,
    max_gap_frames: int = MAX_GAP_BRIDGE_FRAMES,
    max_semitone_jump: float = MAX_GAP_BRIDGE_SEMITONES,
) -> np.ndarray:
    """Linearly bridge brief unvoiced gaps inside a continuous vocal phrase.

    Consonants, vibrato dips, and stem-separation artifacts often drop 2–8 frames
    in the middle of a sung note. Bridging short gaps when the pitch on both
    sides is close keeps the melody ribbon full while preserving real pauses.
    """
    arr = np.asarray(midi_values, dtype=np.float64).copy()
    n = len(arr)
    if n < 3 or max_gap_frames <= 0:
        return arr

    valid = np.isfinite(arr)
    i = 0
    while i < n:
        if valid[i]:
            i += 1
            continue
        gap_start = i
        while i < n and not valid[i]:
            i += 1
        gap_end = i  # first valid index after gap (or n)
        gap_len = gap_end - gap_start

        if gap_start > 0 and gap_end < n and gap_len <= max_gap_frames:
            left_val = arr[gap_start - 1]
            right_val = arr[gap_end]
            if abs(right_val - left_val) <= max_semitone_jump:
                arr[gap_start:gap_end] = np.linspace(
                    left_val, right_val, gap_len + 2, dtype=np.float64
                )[1:-1]
    return arr


def smooth_midi_contour(
    midi_values: np.ndarray,
    window_size: int = MEDIAN_SMOOTH_WINDOW,
) -> np.ndarray:
    """Apply median smoothing per contiguous voiced segment to remove octave jumps.

    Unvoiced frames (NaN) are preserved untouched so silences are never smeared.
    """
    if window_size < 1:
        raise ValueError("window_size must be >= 1")
    if window_size % 2 == 0:
        window_size += 1

    arr = np.asarray(midi_values, dtype=np.float64)
    smoothed = arr.copy()
    valid = np.isfinite(arr)

    if not np.any(valid) or window_size == 1:
        return smoothed

    # Find contiguous runs of voiced frames
    padded = np.concatenate(([False], valid, [False]))
    diff = np.diff(padded.astype(np.int8))
    starts = np.where(diff == 1)[0]
    ends = np.where(diff == -1)[0]

    for start, end in zip(starts, ends):
        seg = arr[start:end]
        if len(seg) < 3:
            smoothed[start:end] = seg
            continue
        k = min(window_size, len(seg))
        if k % 2 == 0:
            k -= 1
        if k >= 3:
            smoothed[start:end] = median_filter(seg, size=k, mode="nearest")
        else:
            smoothed[start:end] = seg

    return smoothed


@dataclass
class PitchCurveResult:
    """Container for extracted vocal pitch contour data."""

    timestamps: np.ndarray
    f0_hz: np.ndarray
    voiced_flag: np.ndarray
    voiced_probs: np.ndarray
    midi_raw: np.ndarray
    midi_smoothed: np.ndarray
    sample_rate: int
    hop_length: int
    frame_length: int
    duration_sec: float
    voiced_prob_threshold: float

    def summary_stats(self) -> dict[str, Any]:
        valid = self.midi_smoothed[np.isfinite(self.midi_smoothed)]
        total_frames = len(self.midi_smoothed)
        voiced_frames = int(len(valid))
        if voiced_frames == 0:
            return {
                "total_frames": total_frames,
                "voiced_frames": 0,
                "voiced_ratio": 0.0,
                "median_midi": None,
                "median_note": None,
                "min_midi": None,
                "max_midi": None,
                "p10_midi": None,
                "p90_midi": None,
            }
        median_midi = float(np.median(valid))
        return {
            "total_frames": total_frames,
            "voiced_frames": voiced_frames,
            "voiced_ratio": round(voiced_frames / max(total_frames, 1), 4),
            "median_midi": round(median_midi, 3),
            "median_note": midi_to_note_name(median_midi),
            "min_midi": round(float(np.min(valid)), 3),
            "max_midi": round(float(np.max(valid)), 3),
            "p10_midi": round(float(np.percentile(valid, 10)), 3),
            "p90_midi": round(float(np.percentile(valid, 90)), 3),
        }

    def save_npz(self, path: Path) -> None:
        np.savez_compressed(
            path,
            timestamps=self.timestamps.astype(np.float32),
            f0_hz=self.f0_hz.astype(np.float32),
            voiced_flag=self.voiced_flag.astype(bool),
            voiced_probs=self.voiced_probs.astype(np.float32),
            midi_raw=self.midi_raw.astype(np.float32),
            midi_smoothed=self.midi_smoothed.astype(np.float32),
            sample_rate=np.int32(self.sample_rate),
            hop_length=np.int32(self.hop_length),
            frame_length=np.int32(self.frame_length),
            duration_sec=np.float32(self.duration_sec),
            voiced_prob_threshold=np.float32(self.voiced_prob_threshold),
            extractor_version=np.int32(PITCH_EXTRACTOR_VERSION),
        )

    def save_json(self, path: Path) -> None:
        def _to_nullable_list(arr: np.ndarray, decimals: int = 4) -> list[float | None]:
            return [
                round(float(x), decimals) if np.isfinite(x) else None
                for x in arr
            ]

        payload = {
            "extractor_version": PITCH_EXTRACTOR_VERSION,
            "sample_rate": self.sample_rate,
            "hop_length": self.hop_length,
            "frame_length": self.frame_length,
            "duration_sec": round(self.duration_sec, 4),
            "voiced_prob_threshold": self.voiced_prob_threshold,
            "stats": self.summary_stats(),
            "timestamps": [round(float(t), 4) for t in self.timestamps],
            "midi": _to_nullable_list(self.midi_smoothed, 3),
            "midi_raw": _to_nullable_list(self.midi_raw, 3),
            "voiced_probs": [round(float(p), 4) for p in self.voiced_probs],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")


def extract_vocal_pitch_curve(
    vocals_path: Path,
    *,
    analysis_sr: int = PYIN_ANALYSIS_SR,
    frame_length: int = PYIN_FRAME_LENGTH,
    hop_length: int = PYIN_HOP_LENGTH,
    fmin_hz: float = PYIN_FMIN_HZ,
    fmax_hz: float = PYIN_FMAX_HZ,
    voiced_prob_threshold: float = VOICED_PROB_THRESHOLD,
    rms_gate_db: float = VOCAL_RMS_GATE_DB,
    median_window: int = MEDIAN_SMOOTH_WINDOW,
    max_gap_bridge_frames: int = MAX_GAP_BRIDGE_FRAMES,
) -> PitchCurveResult:
    """Extract a full, continuous, median-smoothed MIDI vocal pitch curve using librosa.pyin."""
    y, sr = librosa.load(str(vocals_path), sr=analysis_sr, mono=True)
    sr_int = int(sr)
    duration_sec = float(len(y) / sr_int) if sr_int > 0 else 0.0

    # Peak-normalize vocal stem for consistent RMS gating across quiet/loud masters
    peak = float(np.max(np.abs(y))) if len(y) > 0 else 0.0
    if peak > 1e-6:
        y_norm = y / peak
    else:
        y_norm = y

    f0_hz, voiced_flag, voiced_probs = librosa.pyin(
        y_norm,
        fmin=fmin_hz,
        fmax=fmax_hz,
        sr=sr_int,
        frame_length=frame_length,
        hop_length=hop_length,
    )

    rms = librosa.feature.rms(
        y=y_norm,
        frame_length=frame_length,
        hop_length=hop_length,
    )[0]
    n = min(len(f0_hz), len(rms))
    f0_hz = f0_hz[:n]
    voiced_flag = np.asarray(voiced_flag[:n], dtype=bool)
    voiced_probs = np.asarray(voiced_probs[:n], dtype=np.float64)
    rms = rms[:n]

    timestamps = librosa.frames_to_time(
        np.arange(n),
        sr=sr_int,
        hop_length=hop_length,
    )

    rms_threshold = 10.0 ** (rms_gate_db / 20.0)

    # Keep frames that have audible vocal energy AND either pyin's voiced_flag
    # or sufficient voicing probability (recovers breathy/vibrato vocal passages
    # while keeping genuine silence unvoiced).
    keep = (
        (rms >= rms_threshold)
        & (voiced_flag | (voiced_probs >= voiced_prob_threshold))
        & np.isfinite(f0_hz)
        & (f0_hz > 0.0)
    )

    filtered_f0 = np.where(keep, f0_hz, np.nan)
    midi_raw = hz_to_midi(filtered_f0)
    # 1. Remove isolated octave spikes first
    midi_med = smooth_midi_contour(midi_raw, window_size=median_window)
    # 2. Bridge brief consonant/vibrato dropouts within continuous phrases
    midi_bridged = bridge_short_gaps(
        midi_med,
        max_gap_frames=max_gap_bridge_frames,
        max_semitone_jump=MAX_GAP_BRIDGE_SEMITONES,
    )
    # 3. Light final median pass over bridged contour
    midi_smoothed = smooth_midi_contour(midi_bridged, window_size=3)

    return PitchCurveResult(
        timestamps=timestamps,
        f0_hz=filtered_f0,
        voiced_flag=np.isfinite(midi_smoothed),
        voiced_probs=voiced_probs,
        midi_raw=midi_raw,
        midi_smoothed=midi_smoothed,
        sample_rate=sr_int,
        hop_length=hop_length,
        frame_length=frame_length,
        duration_sec=duration_sec,
        voiced_prob_threshold=voiced_prob_threshold,
    )
