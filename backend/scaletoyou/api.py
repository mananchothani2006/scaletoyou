"""FastAPI backend for ScaleToYou (API, SQLite multi-profile persistence, auto chords & static HUD)."""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

import librosa
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from scaletoyou.calibration import (
    calibrate_comfort_shift,
    extract_user_comfort_pitch,
    find_opening_phrase_window,
    load_cached_pitch_curve,
    shift_midi_curve,
)
from scaletoyou.chords import load_or_extract_chords
from scaletoyou.config import DEFAULT_CACHE_ROOT, PITCH_EXTRACTOR_VERSION
from scaletoyou.guitar import compute_guitar_transposition, list_tuning_presets
from scaletoyou.harmony import analyze_interval, snap_to_consonant
from scaletoyou.ingest import ingest_song
from scaletoyou.persistence import SettingsStore
from scaletoyou.pitch import extract_vocal_pitch_curve, midi_to_note_name


class GuitarTransposeRequest(BaseModel):
    delta_s: float = Field(..., description="Vocal shift in semitones")
    tuning_id: str = Field("standard_e", description="Guitar tuning preset ID")
    chords: list[str] = Field(
        default_factory=lambda: ["Am", "F", "C", "G"],
        description="Original song chords to transpose",
    )
    prefer_flats: bool | None = None


class SongSettingsUpdate(BaseModel):
    delta_s: float | None = None
    tuning_id: str | None = None
    chords_csv: str | None = None
    loop_a: float | None = None
    loop_b: float | None = None
    tempo: float | None = None
    rms_gate_db: float | None = None
    profile_id: str | None = None


class ProfileCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    median_midi: float = Field(..., ge=36.0, le=96.0)
    p10_midi: float | None = None
    p90_midi: float | None = None
    low_midi: float | None = None
    high_midi: float | None = None
    preferred_tuning_id: str = "standard_e"
    set_active: bool = True


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    median_midi: float | None = None
    p10_midi: float | None = None
    p90_midi: float | None = None
    low_midi: float | None = None
    high_midi: float | None = None
    preferred_tuning_id: str | None = None


def _decorate_profile(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        **profile,
        "median_note": midi_to_note_name(profile["median_midi"]),
        "low_note": midi_to_note_name(profile["low_midi"]),
        "high_note": midi_to_note_name(profile["high_midi"]),
    }


def _default_frontend_dist() -> Path:
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(
    cache_root: Path | None = None,
    frontend_dist: Path | None = None,
) -> FastAPI:
    root = Path(cache_root) if cache_root is not None else DEFAULT_CACHE_ROOT
    dist_dir = Path(frontend_dist) if frontend_dist is not None else _default_frontend_dist()
    settings_store = SettingsStore(db_path=root / "scaletoyou.db")

    jobs: dict[str, dict[str, Any]] = {}
    jobs_lock = threading.Lock()

    app = FastAPI(
        title="ScaleToYou API",
        version="0.5.0",
        description="Adaptive Vocal Pitch-Contour & Guitar Transposition Trainer",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:8765",
            "http://localhost:8765",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _song_dir(song_hash: str) -> Path:
        if "/" in song_hash or "\\" in song_hash or ".." in song_hash:
            raise HTTPException(status_code=400, detail="Invalid song_hash")
        d = root / song_hash
        if not (d / "metadata.json").is_file():
            raise HTTPException(status_code=404, detail=f"Song '{song_hash}' not found in cache")
        return d

    def _ensure_pitch_curve_upgraded(d: Path) -> None:
        json_path = d / "pitch_curve.json"
        vocals_path = d / "vocals.wav"
        if not json_path.is_file() or not vocals_path.is_file():
            return
        try:
            raw = json.loads(json_path.read_text(encoding="utf-8"))
            if int(raw.get("extractor_version", 1)) >= PITCH_EXTRACTOR_VERSION:
                return
        except Exception:
            return
        curve = extract_vocal_pitch_curve(vocals_path)
        curve.save_npz(d / "pitch_curve.npz")
        curve.save_json(json_path)
        meta_path = d / "metadata.json"
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                meta["pitch_stats"] = curve.summary_stats()
                meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            except Exception:
                pass

    def _recommended_delta_for_profile(
        profile: dict[str, Any] | None,
        song_meta: dict[str, Any],
    ) -> dict[str, Any] | None:
        if profile is None:
            return None
        song_median = song_meta.get("pitch_stats", {}).get("median_midi")
        if song_median is None:
            return None
        override = settings_store.get_profile_song_override(
            profile["id"], song_meta["song_hash"]
        )
        auto_delta = int(round(profile["median_midi"] - float(song_median)))
        delta = float(override["delta_s"]) if override is not None else float(auto_delta)
        song_p10 = song_meta.get("pitch_stats", {}).get("p10_midi")
        song_p90 = song_meta.get("pitch_stats", {}).get("p90_midi")
        exceeds_high = (
            song_p90 is not None and (float(song_p90) + delta) > profile["high_midi"] + 1.0
        )
        exceeds_low = (
            song_p10 is not None and (float(song_p10) + delta) < profile["low_midi"] - 1.0
        )
        return {
            "profile_id": profile["id"],
            "profile_name": profile["name"],
            "auto_delta_s": auto_delta,
            "effective_delta_s": delta,
            "is_overridden": override is not None,
            "exceeds_high": exceeds_high,
            "exceeds_low": exceeds_low,
        }

    # ---- Health ----
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "cache_root": str(root)}

    # ---- Multi-User Vocal Profiles ----
    @app.get("/api/profiles")
    def get_profiles() -> dict[str, Any]:
        profiles = [_decorate_profile(p) for p in settings_store.list_profiles()]
        active = settings_store.get_active_profile()
        return {
            "profiles": profiles,
            "active_profile_id": active["id"] if active else None,
        }

    @app.post("/api/profiles")
    def create_profile(req: ProfileCreateRequest) -> dict[str, Any]:
        p10 = req.p10_midi if req.p10_midi is not None else req.median_midi - 4.0
        p90 = req.p90_midi if req.p90_midi is not None else req.median_midi + 4.0
        profile = settings_store.create_profile(
            name=req.name,
            median_midi=req.median_midi,
            p10_midi=p10,
            p90_midi=p90,
            low_midi=req.low_midi,
            high_midi=req.high_midi,
            preferred_tuning_id=req.preferred_tuning_id,
            set_active=req.set_active,
        )
        return _decorate_profile(profile)

    @app.post("/api/profiles/calibrate")
    async def calibrate_voice_profile(
        audio: UploadFile = File(...),
        name: str = Form("My Voice"),
        preferred_tuning_id: str = Form("standard_e"),
        profile_id: str | None = Form(None),
    ) -> dict[str, Any]:
        """Record/upload an 8s singing/humming sample to create or re-calibrate a Vocal Profile."""
        suffix = Path(audio.filename or "voice_profile.wav").suffix or ".wav"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
            data = await audio.read()
            tmp.write(data)
            tmp.flush()
            try:
                y, sr = librosa.load(tmp.name, sr=None, mono=True)
                stats = extract_user_comfort_pitch(y, int(sr))
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

        low_midi = stats.p10_midi - 2.0
        high_midi = stats.p90_midi + 2.0

        if profile_id:
            updated = settings_store.update_profile(
                profile_id,
                {
                    "name": name,
                    "median_midi": stats.median_midi,
                    "p10_midi": stats.p10_midi,
                    "p90_midi": stats.p90_midi,
                    "low_midi": low_midi,
                    "high_midi": high_midi,
                    "preferred_tuning_id": preferred_tuning_id,
                },
            )
            if updated is None:
                raise HTTPException(status_code=404, detail="Profile not found")
            profile = settings_store.set_active_profile(profile_id) or updated
        else:
            profile = settings_store.create_profile(
                name=name,
                median_midi=stats.median_midi,
                p10_midi=stats.p10_midi,
                p90_midi=stats.p90_midi,
                low_midi=low_midi,
                high_midi=high_midi,
                preferred_tuning_id=preferred_tuning_id,
                set_active=True,
            )

        return {
            "profile": _decorate_profile(profile),
            "vocal_stats": stats.to_dict(),
        }

    @app.put("/api/profiles/{profile_id}")
    def update_profile(profile_id: str, req: ProfileUpdateRequest) -> dict[str, Any]:
        updates = req.model_dump(exclude_unset=True)
        updated = settings_store.update_profile(profile_id, updates)
        if updated is None:
            raise HTTPException(status_code=404, detail="Profile not found")
        return _decorate_profile(updated)

    @app.post("/api/profiles/{profile_id}/activate")
    def activate_profile(profile_id: str) -> dict[str, Any]:
        activated = settings_store.set_active_profile(profile_id)
        if activated is None:
            raise HTTPException(status_code=404, detail="Profile not found")
        return _decorate_profile(activated)

    @app.delete("/api/profiles/{profile_id}")
    def delete_profile(profile_id: str) -> dict[str, Any]:
        ok = settings_store.delete_profile(profile_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Profile not found")
        return {"deleted": profile_id}

    # ---- Songs & Ingestion ----
    @app.get("/api/songs")
    def list_songs() -> dict[str, Any]:
        active_profile = settings_store.get_active_profile()
        songs: list[dict[str, Any]] = []
        if root.is_dir():
            for child in sorted(root.iterdir()):
                meta_path = child / "metadata.json"
                if child.is_dir() and meta_path.is_file():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        meta["settings"] = settings_store.get(meta["song_hash"])
                        meta["profile_match"] = _recommended_delta_for_profile(
                            active_profile, meta
                        )
                        songs.append(meta)
                    except Exception:
                        continue
        songs.sort(key=lambda s: s.get("created_at") or "", reverse=True)
        return {"songs": songs}

    @app.post("/api/songs/ingest")
    async def upload_and_ingest_song(
        file: UploadFile = File(...),
        force: bool = Form(False),
    ) -> dict[str, Any]:
        filename = Path(file.filename or "song.wav").name
        uploads_dir = root / "_uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        job_id = uuid.uuid4().hex[:12]
        staged_path = uploads_dir / f"{job_id}_{filename}"

        with staged_path.open("wb") as out_f:
            shutil.copyfileobj(file.file, out_f)

        with jobs_lock:
            jobs[job_id] = {
                "job_id": job_id,
                "filename": filename,
                "status": "running",
                "stage": "Separating vocals with htdemucs, extracting pitch & chords...",
                "song_hash": None,
                "error": None,
            }

        def _worker() -> None:
            try:
                res = ingest_song(staged_path, cache_root=root, force=force)
                meta_path = res.metadata_path
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if meta.get("source_filename", "").startswith(f"{job_id}_"):
                    meta["source_filename"] = filename
                    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
                # Pre-extract chords during ingestion so they're instant on open
                try:
                    load_or_extract_chords(res.cache_dir)
                except Exception:
                    pass
                with jobs_lock:
                    jobs[job_id]["status"] = "completed"
                    jobs[job_id]["stage"] = "Ready"
                    jobs[job_id]["song_hash"] = res.song_hash
                    jobs[job_id]["cache_hit"] = res.cache_hit
            except Exception as exc:
                with jobs_lock:
                    jobs[job_id]["status"] = "failed"
                    jobs[job_id]["stage"] = "Failed"
                    jobs[job_id]["error"] = str(exc)
            finally:
                try:
                    staged_path.unlink(missing_ok=True)
                except Exception:
                    pass

        threading.Thread(target=_worker, daemon=True).start()
        return {"job_id": job_id, "filename": filename, "status": "running"}

    @app.get("/api/jobs/{job_id}")
    def get_job_status(job_id: str) -> dict[str, Any]:
        with jobs_lock:
            job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return dict(job)

    @app.get("/api/songs/{song_hash}")
    def get_song(
        song_hash: str,
        profile_id: str | None = Query(None),
    ) -> dict[str, Any]:
        d = _song_dir(song_hash)
        metadata = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
        timestamps, midi_smoothed, _ = load_cached_pitch_curve(d)
        start_sec, end_sec = find_opening_phrase_window(timestamps, midi_smoothed)
        profile = (
            settings_store.get_profile(profile_id)
            if profile_id
            else settings_store.get_active_profile()
        )
        return {
            **metadata,
            "opening_phrase": {"start_sec": start_sec, "end_sec": end_sec},
            "settings": settings_store.get(song_hash),
            "profile_match": _recommended_delta_for_profile(profile, metadata),
        }

    @app.get("/api/songs/{song_hash}/chords")
    def get_song_chords(
        song_hash: str,
        force: bool = Query(False),
    ) -> dict[str, Any]:
        """Auto-detect and cache timestamped chords from `instrumental.wav`."""
        d = _song_dir(song_hash)
        try:
            return load_or_extract_chords(d, force=force)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/songs/{song_hash}/settings")
    def get_song_settings(song_hash: str) -> dict[str, Any]:
        _song_dir(song_hash)
        return settings_store.get(song_hash)

    @app.put("/api/songs/{song_hash}/settings")
    def update_song_settings(song_hash: str, body: SongSettingsUpdate) -> dict[str, Any]:
        _song_dir(song_hash)
        updates = body.model_dump(exclude_unset=True)
        profile_id = updates.pop("profile_id", None)
        saved = settings_store.upsert(song_hash, updates)
        if profile_id and "delta_s" in updates:
            settings_store.set_profile_song_override(
                profile_id,
                song_hash,
                delta_s=float(updates["delta_s"]),
                tuning_id=updates.get("tuning_id"),
            )
        return saved

    @app.post("/api/songs/{song_hash}/reextract")
    def reextract_song_pitch_curve(song_hash: str) -> dict[str, Any]:
        d = _song_dir(song_hash)
        vocals_path = d / "vocals.wav"
        if not vocals_path.is_file():
            raise HTTPException(status_code=404, detail="vocals.wav not found")
        curve = extract_vocal_pitch_curve(vocals_path)
        curve.save_npz(d / "pitch_curve.npz")
        curve.save_json(d / "pitch_curve.json")
        meta_path = d / "metadata.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta["pitch_stats"] = curve.summary_stats()
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return {"song_hash": song_hash, "pitch_stats": meta["pitch_stats"]}

    @app.get("/api/songs/{song_hash}/pitch-curve")
    def get_pitch_curve(
        song_hash: str,
        delta_s: float = Query(0.0, ge=-24.0, le=24.0),
    ) -> dict[str, Any]:
        d = _song_dir(song_hash)
        _ensure_pitch_curve_upgraded(d)
        _, _, raw_json = load_cached_pitch_curve(d)
        original_midi = raw_json["midi"]
        shifted_midi = shift_midi_curve(original_midi, delta_s)
        return {
            "song_hash": song_hash,
            "delta_s": round(delta_s, 2),
            "sample_rate": raw_json["sample_rate"],
            "hop_length": raw_json["hop_length"],
            "duration_sec": raw_json["duration_sec"],
            "stats": raw_json["stats"],
            "harmony": analyze_interval(delta_s).to_dict(),
            "timestamps": raw_json["timestamps"],
            "original_midi": original_midi,
            "shifted_midi": shifted_midi,
        }

    @app.get("/api/songs/{song_hash}/audio/{stem}")
    def get_audio_stem(song_hash: str, stem: str) -> FileResponse:
        if stem not in {"instrumental", "vocals"}:
            raise HTTPException(status_code=400, detail="stem must be 'instrumental' or 'vocals'")
        d = _song_dir(song_hash)
        wav_path = d / f"{stem}.wav"
        if not wav_path.is_file():
            raise HTTPException(status_code=404, detail=f"{stem}.wav not found")
        return FileResponse(path=str(wav_path), media_type="audio/wav", filename=f"{stem}.wav")

    @app.post("/api/songs/{song_hash}/calibrate")
    async def calibrate_song(
        song_hash: str,
        audio: UploadFile = File(...),
        start_sec: float | None = Form(None),
        end_sec: float | None = Form(None),
        tuning_id: str = Form("standard_e"),
        chords_csv: str | None = Form(None),
        profile_id: str | None = Form(None),
    ) -> dict[str, Any]:
        d = _song_dir(song_hash)
        suffix = Path(audio.filename or "recording.wav").suffix or ".wav"
        chords = (
            [c.strip() for c in chords_csv.split(",") if c.strip()]
            if chords_csv
            else None
        )

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
            data = await audio.read()
            tmp.write(data)
            tmp.flush()
            try:
                res = calibrate_comfort_shift(
                    d,
                    Path(tmp.name),
                    start_sec=start_sec,
                    end_sec=end_sec,
                    tuning_id=tuning_id,
                    chords=chords,
                )
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

        settings_store.upsert(song_hash, {"delta_s": res["recommended_delta_s"]})
        if profile_id:
            settings_store.set_profile_song_override(
                profile_id,
                song_hash,
                delta_s=float(res["recommended_delta_s"]),
                tuning_id=tuning_id,
            )
        return res

    @app.get("/api/harmony/analyze")
    def harmony_analyze(delta_s: float = Query(0.0, ge=-24.0, le=24.0)) -> dict[str, Any]:
        return analyze_interval(delta_s).to_dict()

    @app.get("/api/harmony/snap")
    def harmony_snap(delta_s: float = Query(0.0, ge=-24.0, le=24.0)) -> dict[str, Any]:
        snapped = snap_to_consonant(delta_s)
        return {
            "input_delta_s": delta_s,
            "snapped_delta_s": snapped,
            "harmony": analyze_interval(snapped).to_dict(),
        }

    @app.get("/api/guitar/tunings")
    def guitar_tunings() -> dict[str, Any]:
        return {"tunings": list_tuning_presets()}

    @app.post("/api/guitar/transpose")
    def guitar_transpose(req: GuitarTransposeRequest) -> dict[str, Any]:
        try:
            plan = compute_guitar_transposition(
                req.delta_s,
                tuning_id=req.tuning_id,
                chords=req.chords,
                prefer_flats=req.prefer_flats,
            )
            return plan.to_dict()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Serve built React HUD if available
    if (dist_dir / "index.html").is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            candidate = (dist_dir / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and str(candidate).startswith(str(dist_dir.resolve()))
            ):
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
