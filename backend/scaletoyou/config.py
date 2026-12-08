"""Configuration and path helpers for ScaleToYou."""

from __future__ import annotations

import os
from pathlib import Path

# Default cache root as specified in the blueprint: ~/.cache/vocal-trainer/<song_hash>/
DEFAULT_CACHE_ROOT = Path(
    os.environ.get("VOCAL_TRAINER_CACHE_DIR", Path.home() / ".cache" / "vocal-trainer")
)

# Phase 1: Pitch extraction parameters
# Resampling vocals to 22050 Hz for pyin gives a 93 ms analysis window at
# frame_length=2048 (crucial for accurate tracking of lower male/female vocals)
# while keeping 11.6 ms hop resolution (~86 Hz, above 60fps canvas).
PYIN_ANALYSIS_SR: int = 22050
PYIN_FRAME_LENGTH: int = 2048
PYIN_HOP_LENGTH: int = 256
PYIN_FMIN_HZ: float = 65.41    # C2
PYIN_FMAX_HZ: float = 1046.50  # C6
VOICED_PROB_THRESHOLD: float = 0.20
VOCAL_RMS_GATE_DB: float = -48.0
MEDIAN_SMOOTH_WINDOW: int = 5
MAX_GAP_BRIDGE_FRAMES: int = 10       # ~115 ms at 22.05kHz / 256 hop
MAX_GAP_BRIDGE_SEMITONES: float = 3.5
PITCH_EXTRACTOR_VERSION: int = 2

# Phase 1: Demucs separation parameters
DEMUCS_MODEL: str = "htdemucs"
