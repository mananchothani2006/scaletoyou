"""Local vocal / instrumental source separation via Demucs (htdemucs).

Strict Audio Rule:
    `instrumental.wav` is NEVER pitch-shifted. It is saved directly from
    htdemucs's `no_vocals.wav` stem in the original key.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from scaletoyou.config import DEMUCS_MODEL


def detect_demucs_device() -> str:
    """Return 'cuda' if PyTorch sees a usable NVIDIA GPU, otherwise 'cpu'."""
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"


def separate_vocals_and_instrumental(
    song_path: Path,
    output_dir: Path,
    *,
    model: str = DEMUCS_MODEL,
    device: str | None = None,
) -> tuple[Path, Path]:
    """Run local htdemucs to produce `vocals.wav` and `instrumental.wav`.

    Args:
        song_path: Path to the input audio file (mp3, wav, flac, m4a, etc.).
        output_dir: Cache directory where `vocals.wav` and `instrumental.wav`
            will be written.
        model: Demucs model name (default: 'htdemucs').
        device: 'cuda', 'cpu', or None to auto-detect.

    Returns:
        Tuple of `(vocals_wav_path, instrumental_wav_path)`.
    """
    song_path = Path(song_path).expanduser().resolve()
    if not song_path.is_file():
        raise FileNotFoundError(f"Input audio file not found: {song_path}")

    output_dir.mkdir(parents=True, exist_ok=True)
    vocals_dst = output_dir / "vocals.wav"
    instrumental_dst = output_dir / "instrumental.wav"

    chosen_device = device or detect_demucs_device()

    with tempfile.TemporaryDirectory(prefix="scaletoyou_demucs_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        cmd = [
            sys.executable,
            "-m",
            "demucs.separate",
            "--two-stems=vocals",
            "-n",
            model,
            "-d",
            chosen_device,
            "-o",
            str(tmp_path),
            str(song_path),
        ]

        result = subprocess.run(cmd, capture_output=True, text=True)

        # If CUDA fails (e.g., OOM on 4GB GPU), transparently retry on CPU
        if result.returncode != 0 and chosen_device == "cuda":
            cmd_cpu = [
                sys.executable,
                "-m",
                "demucs.separate",
                "--two-stems=vocals",
                "-n",
                model,
                "-d",
                "cpu",
                "-o",
                str(tmp_path),
                str(song_path),
            ]
            result = subprocess.run(cmd_cpu, capture_output=True, text=True)

        if result.returncode != 0:
            raise RuntimeError(
                f"Demucs separation failed (exit {result.returncode}):\n"
                f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
            )

        # Demucs writes to <tmp_path>/<model>/<song_stem>/{vocals,no_vocals}.wav
        model_dir = tmp_path / model
        vocals_candidates = list(model_dir.rglob("vocals.wav"))
        no_vocals_candidates = list(model_dir.rglob("no_vocals.wav"))

        if not vocals_candidates or not no_vocals_candidates:
            raise RuntimeError(
                f"Expected vocals.wav and no_vocals.wav under {model_dir}, "
                f"found: {list(model_dir.rglob('*'))}"
            )

        shutil.move(str(vocals_candidates[0]), str(vocals_dst))
        shutil.move(str(no_vocals_candidates[0]), str(instrumental_dst))

    return vocals_dst, instrumental_dst
