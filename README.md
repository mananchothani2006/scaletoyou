# ScaleToYou

[![CI](https://github.com/mananchothani2006/scaletoyou/actions/workflows/ci.yml/badge.svg)](https://github.com/mananchothani2006/scaletoyou/actions/workflows/ci.yml)

**Adaptive Vocal Pitch-Contour & Guitar Transposition Trainer** — a local-first desktop/web audio app for singer-guitarists to practice any song in their natural vocal range without degrading the original song's audio quality.

![ScaleToYou 60fps Pitch-Tracking HUD, Ghost Curve & Live SVG Chord Strip](docs/screenshots/pitch_hud.png)

---

## Architecture

```mermaid
flowchart LR
    A["Song Upload / CLI Ingest"] --> B["SHA-256 Cache Check (~/.cache/vocal-trainer)"]
    B -->|Cache Miss| C["Local htdemucs (vocals.wav + instrumental.wav)"]
    C --> D["librosa.pyin Contour + Constant-Q / Viterbi Chords"]
    B -->|Cache Hit| E["FastAPI + SQLite (Multi-User Vocal Profiles)"]
    D --> E
    E -->|REST + Audio Streams| F["React 19 + 60fps HTML5 Canvas HUD"]
    G["Live Mic (Web Audio API)"] --> H["80–1000 Hz Bandpass + YIN (<20 ms)"]
    H --> F
    E --> I["Capo Optimizer + Live SVG Chord Diagrams"]
```

- **Ingestion & Caching (`backend/scaletoyou/ingest.py`, `separator.py`, `pitch.py`, `chords.py`):** Content-addressed via SHA-256 so each song is separated once by `htdemucs`, analyzed with `librosa.pyin` (`22.05 kHz`, `hop=256`, `11.6 ms` resolution) and HPSS + Constant-Q + Viterbi chord decoding, and cached on disk.
- **API & Multi-Profile State (`api.py`, `persistence.py`, `calibration.py`, `guitar.py`):** FastAPI serves the compiled SPA, audio stems, SQLite-backed singer vocal range profiles, automatic comfort-range shift ($\Delta s$), and open-shape guitar capo optimization.
- **Real-Time Browser DSP (`frontend/src/audio/yin.ts`, `PitchCanvas.tsx`, `ChordDiagram.tsx`):** Runs an `80–1000 Hz` bandpass filter + YIN fundamental estimator directly in the Web Audio API, feeding a 60fps HTML5 Canvas HUD alongside a live `NOW PLAYING → NEXT` SVG chord strip.

---

## Benchmarks (4 GB VRAM / CPU)

Measured on a 4 GB VRAM laptop GPU / Intel Core i5-10300H CPU (`22.05 kHz` pyin analysis, `48 kHz` browser Web Audio):

| Workload | 4 GB VRAM GPU (CUDA) | CPU Fallback (i5-10300H) | Notes |
| :--- | :---: | :---: | :--- |
| **`htdemucs` Separation (3-min stereo track)** | `~30–45 s` | `~3.5–5 min` | Runs once per track; SHA-256 cached thereafter |
| **Peak VRAM (`htdemucs` inference)** | `~2.4 GB` | `0 GB` | Fits comfortably inside 4 GB VRAM budget |
| **Cached Track Reload** | `<50 ms` | `<50 ms` | Reads cached stems + JSON contour & chords |
| **Browser YIN Mic Pitch Tracking** | — | `<20 ms` | 1024-sample PCM frame + parabolic tau refinement |
| **Canvas Pitch HUD Render** | — | `60 fps` (`16.7 ms`) | 11.6 ms pyin contour resolution + ghost curve |

---

## Core Design Principles

1. **Unshifted Karaoke Backing Track:** Local `htdemucs` splits any song into `vocals.wav` and `instrumental.wav`. The instrumental track is never pitch-shifted, keeping the karaoke backing crisp and artifact-free.
2. **Continuous Visual Pitch-Curve Shifting:** Extracts the original vocal melody as a continuous logarithmic MIDI pitch curve (`MIDI = 69 + 12 * log2(f0 / 440)`) and shifts only the visual curve by $\Delta s$ semitones.
3. **Harmonic Interval Awareness:** Displays the musical interval of $\Delta s$ against the unshifted backing track (e.g., `-5 st · Perfect 4th`, `-7 st · Perfect 5th`, `-12 st · Octave`) with one-click snapping to the nearest consonant interval.
4. **Independent Guitar Transposition & Capo Optimizer:** Auto-detects chords from `instrumental.wav` and computes both direct transpositions and the **Easiest Playable Capo** (maximizing open guitar shapes to avoid barre chords), complete with live-synced chord prompts and SVG chord diagrams.

---

## Tech Stack

- **Backend:** Python 3.11–3.12, FastAPI, Uvicorn, PyTorch + `demucs` (`htdemucs`), `librosa`, `scipy`, `soundfile`, SQLite
- **Frontend:** React 19, TypeScript, Vite, HTML5 Canvas (60fps), Web Audio API (YIN pitch tracking, bandpass filter, PCM WAV recorder, guide synth)

---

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

Starts FastAPI on `http://127.0.0.1:8765` and opens ScaleToYou in an app window. Pre-ingest songs from the CLI with:
```bash
.venv/bin/python ingest.py /path/to/song.mp3
```

### 4. Run Tests
```bash
.venv/bin/pytest -v tests/
```

---

## License

MIT — see [LICENSE](LICENSE).
