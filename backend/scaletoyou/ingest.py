"""Phase 1 ingestion pipeline: hash -> cache -> htdemucs -> pyin pitch curve."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scaletoyou.config import (
    DEFAULT_CACHE_ROOT,
    DEMUCS_MODEL,
    MEDIAN_SMOOTH_WINDOW,
    PYIN_FRAME_LENGTH,
    PYIN_HOP_LENGTH,
    VOICED_PROB_THRESHOLD,
)
from scaletoyou.pitch import extract_vocal_pitch_curve
from scaletoyou.separator import detect_demucs_device, separate_vocals_and_instrumental


def hash_file_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute a deterministic SHA-256 hex digest for an audio file."""
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class IngestedSong:
    """Paths and metadata for an ingested & cached song."""

    song_hash: str
    cache_dir: Path
    vocals_path: Path
    instrumental_path: Path
    pitch_curve_json: Path
    pitch_curve_npz: Path
    metadata_path: Path
    metadata: dict[str, Any]
    cache_hit: bool


def ingest_song(
    song_path: Path,
    *,
    cache_root: Path = DEFAULT_CACHE_ROOT,
    force: bool = False,
    device: str | None = None,
    demucs_model: str = DEMUCS_MODEL,
    voiced_prob_threshold: float = VOICED_PROB_THRESHOLD,
    median_window: int = MEDIAN_SMOOTH_WINDOW,
) -> IngestedSong:
    """Ingest a song locally once and cache all Phase 1 artifacts.

    Artifacts written under `<cache_root>/<song_hash>/`:
      - vocals.wav
      - instrumental.wav (unshifted original-key karaoke backing track)
      - pitch_curve.npz
      - pitch_curve.json
      - metadata.json
    """
    song_path = Path(song_path).expanduser().resolve()
    if not song_path.is_file():
        raise FileNotFoundError(f"Audio file not found: {song_path}")

    song_hash = hash_file_sha256(song_path)[:16]
    cache_dir = Path(cache_root).expanduser() / song_hash

    vocals_path = cache_dir / "vocals.wav"
    instrumental_path = cache_dir / "instrumental.wav"
    pitch_curve_json = cache_dir / "pitch_curve.json"
    pitch_curve_npz = cache_dir / "pitch_curve.npz"
    metadata_path = cache_dir / "metadata.json"

    required_files = [
        vocals_path,
        instrumental_path,
        pitch_curve_json,
        pitch_curve_npz,
        metadata_path,
    ]
    if not force and all(p.is_file() for p in required_files):
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        return IngestedSong(
            song_hash=song_hash,
            cache_dir=cache_dir,
            vocals_path=vocals_path,
            instrumental_path=instrumental_path,
            pitch_curve_json=pitch_curve_json,
            pitch_curve_npz=pitch_curve_npz,
            metadata_path=metadata_path,
            metadata=metadata,
            cache_hit=True,
        )

    cache_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    chosen_device = device or detect_demucs_device()
    print(f"[1/2] Separating stems with {demucs_model} on {chosen_device}...", flush=True)
    separate_vocals_and_instrumental(
        song_path,
        cache_dir,
        model=demucs_model,
        device=chosen_device,
    )
    t_sep = time.perf_counter() - t0
    print(f"      Done in {t_sep:.1f}s -> vocals.wav & instrumental.wav", flush=True)

    print(
        f"[2/2] Extracting vocal pitch curve (pyin, frame={PYIN_FRAME_LENGTH}, hop={PYIN_HOP_LENGTH})...",
        flush=True,
    )
    t1 = time.perf_counter()
    curve = extract_vocal_pitch_curve(
        vocals_path,
        frame_length=PYIN_FRAME_LENGTH,
        hop_length=PYIN_HOP_LENGTH,
        voiced_prob_threshold=voiced_prob_threshold,
        median_window=median_window,
    )
    curve.save_npz(pitch_curve_npz)
    curve.save_json(pitch_curve_json)
    t_pyin = time.perf_counter() - t1
    print(f"      Done in {t_pyin:.1f}s -> pitch_curve.json & pitch_curve.npz", flush=True)

    stats = curve.summary_stats()
    metadata: dict[str, Any] = {
        "song_hash": song_hash,
        "source_filename": song_path.name,
        "source_path": str(song_path),
        "demucs_model": demucs_model,
        "sample_rate": curve.sample_rate,
        "duration_sec": round(curve.duration_sec, 4),
        "pyin": {
            "frame_length": PYIN_FRAME_LENGTH,
            "hop_length": PYIN_HOP_LENGTH,
            "voiced_prob_threshold": voiced_prob_threshold,
            "median_window": median_window,
        },
        "pitch_stats": stats,
        "timings_sec": {
            "separation": round(t_sep, 2),
            "pitch_extraction": round(t_pyin, 2),
            "total": round(time.perf_counter() - t0, 2),
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return IngestedSong(
        song_hash=song_hash,
        cache_dir=cache_dir,
        vocals_path=vocals_path,
        instrumental_path=instrumental_path,
        pitch_curve_json=pitch_curve_json,
        pitch_curve_npz=pitch_curve_npz,
        metadata_path=metadata_path,
        metadata=metadata,
        cache_hit=False,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Phase 1: Separate vocals/karaoke with htdemucs and extract vocal MIDI pitch curve."
    )
    parser.add_argument("song_file", type=Path, help="Path to the input audio file.")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=DEFAULT_CACHE_ROOT,
        help=f"Cache directory root (default: {DEFAULT_CACHE_ROOT})",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-run separation and pitch extraction even if cached.",
    )
    parser.add_argument(
        "--device",
        choices=["cuda", "cpu"],
        default=None,
        help="Force Demucs device (default: auto-detect CUDA).",
    )
    parser.add_argument(
        "--voiced-threshold",
        type=float,
        default=VOICED_PROB_THRESHOLD,
        help=f"Minimum pyin voiced probability (default: {VOICED_PROB_THRESHOLD}).",
    )
    args = parser.parse_args(argv)

    result = ingest_song(
        args.song_file,
        cache_root=args.cache_dir,
        force=args.force,
        device=args.device,
        voiced_prob_threshold=args.voiced_threshold,
    )

    status = "CACHE HIT" if result.cache_hit else "INGESTED"
    stats = result.metadata["pitch_stats"]
    print(f"\n[{status}] {result.metadata['source_filename']} ({result.song_hash})")
    print(f"  Cache dir:    {result.cache_dir}")
    print(f"  Duration:     {result.metadata['duration_sec']:.2f}s @ {result.metadata['sample_rate']} Hz")
    print(
        f"  Vocal range:  median={stats['median_note']} ({stats['median_midi']} MIDI), "
        f"p10–p90={stats['p10_midi']}–{stats['p90_midi']} MIDI, "
        f"voiced={stats['voiced_ratio'] * 100:.1f}%"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
