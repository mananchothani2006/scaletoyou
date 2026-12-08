# ScaleToYou

**Adaptive Vocal Pitch-Contour & Guitar Transposition Trainer** — a local-first desktop/web audio app for singer-guitarists to practice any song in their natural vocal range without degrading the original song's audio quality.

## Core Design Principles

1. **Unshifted Karaoke Backing Track**: Local `htdemucs` splits any song into `vocals.wav` and `instrumental.wav`. The instrumental track is **never pitch-shifted**, keeping the karaoke backing crisp and artifact-free.
2. **Continuous Visual Pitch-Curve Shifting**: Extracts the original vocal melody as a continuous logarithmic MIDI pitch curve (`MIDI = 69 + 12 * log2(f0 / 440)`) and shifts **only the visual curve** by $\Delta s$ semitones.
3. **Harmonic Interval Awareness**: Displays the musical interval of $\Delta s$ against the unshifted backing track (e.g., `-5 st · Perfect 4th`, `-7 st · Perfect 5th`, `-12 st · Octave`) with one-click snapping to the nearest consonant interval.
4. **Independent Guitar Transposition & Capo Optimizer**: Auto-detects chords from `instrumental.wav` and computes both direct transpositions and the **Easiest Playable Capo** (maximizing open guitar shapes to avoid barre chords), complete with live-synced chord prompts and SVG chord diagrams.

## Features

- **Local Stem Separation & Caching**: SHA-256 cached `htdemucs` separation (CUDA-accelerated with CPU fallback) + `librosa.pyin` vocal contour extraction with octave-jump smoothing and gap bridging.
- **Multi-User Vocal Range Profiles**: Record an 8-second voice profile (or pick a vocal preset) for one or more singers in SQLite; switching profiles automatically recalculates $\Delta s$ and guitar chords for every song.
- **Two Practice Modes**:
  - **Scale to Me**: Follow your scaled comfort-range curve (turns green within `±35c` of your shifted melody, with the original song shown as a dashed ghost curve).
  - **Match Song**: Practice hitting the original singer's exact pitch (turns green only when matching the original song).
- **60fps Pitch-Tracking HUD**:
  - Real-time low-latency (`<20ms`) YIN microphone pitch tracking with an `80–1000 Hz` bandpass filter and adjustable RMS noise gate.
  - Pitch-locked tempo control (`70%–100%`), A-B Phrase Looper, optional Original Vocals Monitor, and an optional Shifted Guide Tone synth.
- **Automatic Chord Detection & SVG Diagrams**: HPSS + Constant-Q chromagram + Viterbi chord decoding on `instrumental.wav`, live `NOW PLAYING → NEXT` chord strip, and SVG guitar fingering diagrams.

## Tech Stack

- **Backend**: Python 3.11–3.12, FastAPI, Uvicorn, PyTorch + `demucs` (`htdemucs`), `librosa`, `scipy`, `soundfile`, SQLite
- **Frontend**: React 19, TypeScript, Vite, HTML5 Canvas (60fps), Web Audio API (YIN pitch tracking, bandpass filter, PCM WAV recorder, guide synth)

## Quickstart

### Prerequisites
- Python `3.11` or `3.12` (see `mise.toml`)
- Node.js `18+` & `npm`
- `ffmpeg`

### 1. Backend Setup
```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

### 2. Frontend Build
```bash
npm --prefix frontend install
npm --prefix frontend run build
```

### 3. Launch the App
```bash
./launch.sh
```
This starts the local FastAPI server on `http://127.0.0.1:8765` and opens ScaleToYou in a dedicated app window. You can upload songs directly from the sidebar or pre-ingest from the CLI:

```bash
.venv/bin/python ingest.py /path/to/song.mp3
```

### 4. Run Tests
```bash
.venv/bin/pytest -v tests/
```

## License

MIT — see [LICENSE](LICENSE).
