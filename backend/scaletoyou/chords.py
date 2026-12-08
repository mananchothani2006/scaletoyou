"""Automatic local chord detection from `instrumental.wav`.

Uses harmonic-percussive separation + Constant-Q chromagram + 24 major/minor
chord templates with Viterbi decoding so chords hold steady across musical
phrases instead of jittering frame-by-frame.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import librosa
import numpy as np

CHORD_NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
CHORD_EXTRACTOR_VERSION = 1


def _build_chord_templates() -> tuple[list[str], np.ndarray]:
    """Build L2-normalized templates for 12 Major + 12 Minor triads (24 classes)."""
    labels: list[str] = []
    templates: list[np.ndarray] = []

    # Major triads (root=1.0, major 3rd=0.8, perfect 5th=0.85)
    for root in range(12):
        vec = np.zeros(12, dtype=np.float64)
        vec[root] = 1.0
        vec[(root + 4) % 12] = 0.8
        vec[(root + 7) % 12] = 0.85
        vec /= np.linalg.norm(vec)
        labels.append(CHORD_NOTES[root])
        templates.append(vec)

    # Minor triads (root=1.0, minor 3rd=0.8, perfect 5th=0.85)
    for root in range(12):
        vec = np.zeros(12, dtype=np.float64)
        vec[root] = 1.0
        vec[(root + 3) % 12] = 0.8
        vec[(root + 7) % 12] = 0.85
        vec /= np.linalg.norm(vec)
        labels.append(f"{CHORD_NOTES[root]}m")
        templates.append(vec)

    return labels, np.stack(templates, axis=0)


CHORD_LABELS, CHORD_TEMPLATES = _build_chord_templates()


def _viterbi_smooth(scores: np.ndarray, stay_bonus: float = 0.35) -> np.ndarray:
    """Decode the most likely steady chord sequence via log-additive Viterbi."""
    n_frames, n_states = scores.shape
    if n_frames == 0:
        return np.array([], dtype=np.int32)

    dp = np.zeros((n_frames, n_states), dtype=np.float64)
    back = np.zeros((n_frames, n_states), dtype=np.int32)
    dp[0] = scores[0]

    for t in range(1, n_frames):
        prev = dp[t - 1]
        best_any_idx = int(np.argmax(prev))
        best_any_val = prev[best_any_idx]

        for s in range(n_states):
            stay_val = prev[s] + stay_bonus
            switch_val = best_any_val
            if stay_val >= switch_val:
                dp[t, s] = scores[t, s] + stay_val
                back[t, s] = s
            else:
                dp[t, s] = scores[t, s] + switch_val
                back[t, s] = best_any_idx

    path = np.zeros(n_frames, dtype=np.int32)
    path[-1] = int(np.argmax(dp[-1]))
    for t in range(n_frames - 2, -1, -1):
        path[t] = back[t + 1, path[t + 1]]
    return path


def extract_chords_from_audio(
    audio_path: Path,
    *,
    analysis_sr: int = 22050,
    hop_length: int = 4096,  # ~185 ms per chord analysis frame
    min_segment_sec: float = 0.65,
    stay_bonus: float = 0.42,
) -> dict[str, Any]:
    """Detect timestamped chords and dominant progression from `instrumental.wav`."""
    y, sr = librosa.load(str(audio_path), sr=analysis_sr, mono=True)
    sr_int = int(sr)
    duration_sec = float(len(y) / sr_int) if sr_int > 0 else 0.0

    if len(y) < hop_length:
        return {
            "extractor_version": CHORD_EXTRACTOR_VERSION,
            "duration_sec": round(duration_sec, 3),
            "detected_key": "N/A",
            "unique_chords": [],
            "timeline": [],
        }

    # Isolate harmonic content so drums/percussion don't confuse chord matching
    y_harm = librosa.effects.harmonic(y, margin=2.0)

    chroma = librosa.feature.chroma_cqt(
        y=y_harm,
        sr=sr_int,
        hop_length=hop_length,
        bins_per_octave=36,
    )
    # Normalize chroma frames (n_frames x 12)
    chroma_t = chroma.T.astype(np.float64)
    norms = np.linalg.norm(chroma_t, axis=1, keepdims=True)
    energy = norms.squeeze(-1)
    safe_norms = np.where(norms > 1e-6, norms, 1.0)
    chroma_norm = chroma_t / safe_norms

    # Cosine similarity against 24 major/minor chord templates
    scores = chroma_norm @ CHORD_TEMPLATES.T  # (n_frames, 24)
    state_path = _viterbi_smooth(scores, stay_bonus=stay_bonus)

    frame_times = librosa.frames_to_time(
        np.arange(len(state_path)), sr=sr_int, hop_length=hop_length
    )

    # Silence threshold so silent intro/outro doesn't emit phantom chords
    med_energy = float(np.median(energy)) if len(energy) > 0 else 0.0
    silence_thresh = max(med_energy * 0.12, 1e-4)

    raw_segments: list[dict[str, Any]] = []
    cur_chord: str | None = None
    seg_start = 0.0

    for i, state_idx in enumerate(state_path):
        t = float(frame_times[i])
        label = "N" if energy[i] < silence_thresh else CHORD_LABELS[int(state_idx)]
        if cur_chord is None:
            cur_chord = label
            seg_start = t
        elif label != cur_chord:
            raw_segments.append(
                {"start_sec": round(seg_start, 3), "end_sec": round(t, 3), "chord": cur_chord}
            )
            cur_chord = label
            seg_start = t

    if cur_chord is not None:
        raw_segments.append(
            {
                "start_sec": round(seg_start, 3),
                "end_sec": round(duration_sec, 3),
                "chord": cur_chord,
            }
        )

    # Merge ultra-short blip segments (< min_segment_sec) into neighbors
    merged: list[dict[str, Any]] = []
    for seg in raw_segments:
        seg_dur = seg["end_sec"] - seg["start_sec"]
        if seg["chord"] == "N":
            if merged and merged[-1]["chord"] == "N":
                merged[-1]["end_sec"] = seg["end_sec"]
            else:
                merged.append(seg)
            continue

        if seg_dur < min_segment_sec and merged:
            merged[-1]["end_sec"] = seg["end_sec"]
        elif merged and merged[-1]["chord"] == seg["chord"]:
            merged[-1]["end_sec"] = seg["end_sec"]
        else:
            merged.append(seg)

    # Drop leading/trailing silence ("N") from unique chord summary, rank by duration
    dur_by_chord: Counter[str] = Counter()
    for seg in merged:
        if seg["chord"] != "N":
            dur_by_chord[seg["chord"]] += seg["end_sec"] - seg["start_sec"]

    # Top chords covering the song (up to 8 main chords)
    top_chords = [c for c, _ in dur_by_chord.most_common(8)]
    detected_key = top_chords[0] if top_chords else "N/A"

    # Keep only non-silent chord events in timeline for clean UI display
    timeline = [s for s in merged if s["chord"] != "N"]

    return {
        "extractor_version": CHORD_EXTRACTOR_VERSION,
        "duration_sec": round(duration_sec, 3),
        "detected_key": detected_key,
        "unique_chords": top_chords,
        "timeline": timeline,
    }


def load_or_extract_chords(cache_dir: Path, *, force: bool = False) -> dict[str, Any]:
    """Load cached `chords.json` or run chord extraction on `instrumental.wav`."""
    chords_path = cache_dir / "chords.json"
    if not force and chords_path.is_file():
        try:
            data = json.loads(chords_path.read_text(encoding="utf-8"))
            if int(data.get("extractor_version", 0)) >= CHORD_EXTRACTOR_VERSION:
                return data
        except Exception:
            pass

    inst_path = cache_dir / "instrumental.wav"
    if not inst_path.is_file():
        raise FileNotFoundError(f"instrumental.wav not found in {cache_dir}")

    data = extract_chords_from_audio(inst_path)
    chords_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data
