import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AudioWaveform,
  Loader2,
  Mic,
  MicOff,
  Music2,
  Pause,
  Play,
  Repeat,
  Settings,
  Sliders,
  Sparkles,
  Upload,
  User,
  Volume2,
} from "lucide-react";
import {
  activateProfile,
  calibrateComfortPitch,
  getAudioStemUrl,
  getPitchCurve,
  getSong,
  getSongChords,
  listGuitarTunings,
  listProfiles,
  listSongs,
  pollIngestJob,
  saveSongSettings,
  transposeGuitar,
  uploadAndIngestSong,
} from "./api";
import { GuideSynth } from "./audio/guideSynth";
import { recordMicWav } from "./audio/recorder";
import { detectPitchYin, midiToNoteName } from "./audio/yin";
import { GuitarPanel } from "./components/GuitarPanel";
import {
  PitchCanvas,
  sampleTargetMidiAt,
  type LivePitchPoint,
  type PracticeMode,
} from "./components/PitchCanvas";
import { ProfileModal } from "./components/ProfileModal";
import type {
  CalibrationResult,
  DetectedChordsPayload,
  GuitarTranspositionPlan,
  IngestJobStatus,
  PitchCurvePayload,
  SongSummary,
  TuningPreset,
  VocalProfile,
} from "./types";

function formatTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export function App() {
  const [songs, setSongs] = useState<SongSummary[]>([]);
  const [selectedHash, setSelectedHash] = useState<string | null>(null);
  const [selectedSong, setSelectedSong] = useState<SongSummary | null>(null);
  const [curve, setCurve] = useState<PitchCurvePayload | null>(null);
  const [deltaS, setDeltaS] = useState<number>(0);

  // Multi-user Vocal Profiles state
  const [profiles, setProfiles] = useState<VocalProfile[]>([]);
  const [activeProfileId, setActiveProfileId] = useState<string | null>(null);
  const [profileModalOpen, setProfileModalOpen] = useState(false);

  // Guitar & Auto-Detected Chords state
  const [tunings, setTunings] = useState<TuningPreset[]>([]);
  const [tuningId, setTuningId] = useState<string>("standard_e");
  const [chordsCsv, setChordsCsv] = useState<string>("Am, F, C, G");
  const [guitarPlan, setGuitarPlan] = useState<GuitarTranspositionPlan | null>(null);
  const [detectedChords, setDetectedChords] = useState<DetectedChordsPayload | null>(null);
  const [detectingChords, setDetectingChords] = useState(false);

  // Playback & Practice HUD state
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [tempo, setTempo] = useState(1.0);
  const [vocalMonitor, setVocalMonitor] = useState(false);
  const [guideToneEnabled, setGuideToneEnabled] = useState(false);
  const [practiceMode, setPracticeMode] = useState<PracticeMode>("scale");
  const [showOriginalGhost, setShowOriginalGhost] = useState(true);
  const [loopA, setLoopA] = useState<number | null>(null);
  const [loopB, setLoopB] = useState<number | null>(null);
  const [loopEnabled, setLoopEnabled] = useState(false);

  // Live Mic Tracking state
  const [micActive, setMicActive] = useState(false);
  const [rmsGateDb, setRmsGateDb] = useState(-45);
  const [micRmsDb, setMicRmsDb] = useState(-90);
  const [liveNoteLabel, setLiveNoteLabel] = useState("—");

  // Calibration & Ingestion state
  const [calibrating, setCalibrating] = useState(false);
  const [calibCountdown, setCalibCountdown] = useState(0);
  const [calibResult, setCalibResult] = useState<CalibrationResult | null>(null);
  const [ingestJob, setIngestJob] = useState<IngestJobStatus | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Refs for 60fps Canvas & audio engines
  const instAudioRef = useRef<HTMLAudioElement | null>(null);
  const vocalsAudioRef = useRef<HTMLAudioElement | null>(null);
  const currentTimeRef = useRef<number>(0);
  const liveTrailRef = useRef<LivePitchPoint[]>([]);
  const liveCurrentMidiRef = useRef<number | null>(null);
  const guideSynthRef = useRef<GuideSynth | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Mic Web Audio refs
  const micStreamRef = useRef<MediaStream | null>(null);
  const micCtxRef = useRef<AudioContext | null>(null);
  const micAnalyserRef = useRef<AnalyserNode | null>(null);
  const micBufRef = useRef<Float32Array<ArrayBuffer> | null>(null);
  const medianBufRef = useRef<number[]>([]);

  // Load song library + guitar tunings on startup
  const refreshSongs = useCallback(async (selectAfter?: string) => {
    try {
      const list = await listSongs();
      setSongs(list);
      if (selectAfter) {
        setSelectedHash(selectAfter);
      } else if (list.length > 0) {
        setSelectedHash((prev) => prev ?? list[0].song_hash);
      }
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Failed to load songs");
    }
  }, []);

  const refreshProfiles = useCallback(async (openIfEmpty = false) => {
    try {
      const data = await listProfiles();
      setProfiles(data.profiles);
      setActiveProfileId(data.active_profile_id);
      if (openIfEmpty && data.profiles.length === 0) {
        setProfileModalOpen(true);
      }
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    void refreshSongs();
    void refreshProfiles(true);
    void listGuitarTunings().then(setTunings).catch(() => {});
    const synth = new GuideSynth();
    guideSynthRef.current = synth;
    return () => synth.dispose();
  }, [refreshSongs, refreshProfiles]);

  const activeProfile = useMemo(
    () => profiles.find((p) => p.id === activeProfileId) ?? null,
    [profiles, activeProfileId]
  );

  // Load selected song metadata, profile-matched delta_s, & auto-detected chords
  useEffect(() => {
    if (!selectedHash) return;
    setErrorMsg(null);
    setCalibResult(null);
    setIsPlaying(false);
    currentTimeRef.current = 0;
    setCurrentTime(0);
    liveTrailRef.current = [];
    setDetectedChords(null);

    void getSong(selectedHash, activeProfileId)
      .then((song) => {
        setSelectedSong(song);
        const s = song.settings;
        const pm = song.profile_match;
        if (pm) {
          setDeltaS(pm.effective_delta_s);
        } else if (s) {
          setDeltaS(s.delta_s ?? 0);
        } else {
          setDeltaS(0);
        }

        const chosenTuning =
          s?.tuning_id || activeProfile?.preferred_tuning_id || "standard_e";
        setTuningId(chosenTuning);
        setTempo(s?.tempo || 1.0);
        setLoopA(s?.loop_a ?? null);
        setLoopB(s?.loop_b ?? null);
        setLoopEnabled(s?.loop_a !== null && s?.loop_b !== null && s?.loop_a !== undefined && s?.loop_b !== undefined);
        setRmsGateDb(s?.rms_gate_db ?? -45);

        const savedChords = s?.chords_csv?.trim() || "";
        if (savedChords) {
          setChordsCsv(savedChords);
        }

        // Auto-detect chords from instrumental.wav (cached after first run)
        setDetectingChords(true);
        void getSongChords(selectedHash)
          .then((ch) => {
            setDetectedChords(ch);
            if (!savedChords && ch.unique_chords.length > 0) {
              setChordsCsv(ch.unique_chords.slice(0, 6).join(", "));
            }
          })
          .catch(() => {})
          .finally(() => setDetectingChords(false));
      })
      .catch((e) => setErrorMsg(e instanceof Error ? e.message : "Failed to load song"));
  }, [selectedHash, activeProfileId, activeProfile?.preferred_tuning_id]);

  // Load pitch curve whenever song or delta_s changes
  useEffect(() => {
    if (!selectedHash) return;
    void getPitchCurve(selectedHash, deltaS)
      .then(setCurve)
      .catch((e) => setErrorMsg(e instanceof Error ? e.message : "Failed to load pitch curve"));
  }, [selectedHash, deltaS]);

  // Update Guitar Transposition plan whenever deltaS / tuning / chords change
  useEffect(() => {
    const chords = chordsCsv
      .split(",")
      .map((c) => c.trim())
      .filter(Boolean);
    void transposeGuitar(deltaS, tuningId, chords)
      .then(setGuitarPlan)
      .catch(() => {});
  }, [deltaS, tuningId, chordsCsv]);

  // Debounced persistence to SQLite (also saves per-profile song delta_s override)
  useEffect(() => {
    if (!selectedHash) return;
    const id = window.setTimeout(() => {
      void saveSongSettings(selectedHash, {
        delta_s: deltaS,
        tuning_id: tuningId,
        chords_csv: chordsCsv,
        loop_a: loopA,
        loop_b: loopB,
        tempo,
        rms_gate_db: rmsGateDb,
        profile_id: activeProfileId,
      }).catch(() => {});
    }, 450);
    return () => window.clearTimeout(id);
  }, [selectedHash, activeProfileId, deltaS, tuningId, chordsCsv, loopA, loopB, tempo, rmsGateDb]);

  // Keep pitch-locked playbackRate synced (NEVER pitch-shift instrumental.wav!)
  useEffect(() => {
    const applyTempo = (el: HTMLAudioElement | null) => {
      if (!el) return;
      el.playbackRate = tempo;
      // Pitch-locked time stretching in browser audio engine
      (el as HTMLAudioElement & { preservesPitch?: boolean }).preservesPitch = true;
    };
    applyTempo(instAudioRef.current);
    applyTempo(vocalsAudioRef.current);
  }, [tempo, selectedHash]);

  // Guide synth toggle
  useEffect(() => {
    guideSynthRef.current?.setEnabled(guideToneEnabled);
  }, [guideToneEnabled]);

  // Compute shiftedMidi synchronously from original_midi + deltaS so shifting is
  // instantaneous (0ms lag) and live mic grading always matches the visible curve.
  const computedShiftedMidi = useMemo<(number | null)[]>(() => {
    if (!curve) return [];
    return curve.original_midi.map((m) => (m === null ? null : +(m + deltaS).toFixed(3)));
  }, [curve, deltaS]);

  const activeTargetMidi = useMemo<(number | null)[]>(() => {
    if (!curve) return [];
    return practiceMode === "scale" ? computedShiftedMidi : curve.original_midi;
  }, [curve, practiceMode, computedShiftedMidi]);

  // Clear stale trail colorings when switching practice mode or deltaS
  useEffect(() => {
    liveTrailRef.current = [];
  }, [practiceMode, deltaS]);

  // 60fps audio playhead + A-B loop + guide synth + real-time YIN mic loop
  useEffect(() => {
    let rafId = 0;
    let lastUiTick = 0;

    const tick = (ts: number) => {
      const inst = instAudioRef.current;
      const voc = vocalsAudioRef.current;

      if (inst) {
        let t = inst.currentTime;
        // Enforce A-B Phrase Looper
        if (
          loopEnabled &&
          loopA !== null &&
          loopB !== null &&
          loopB > loopA &&
          !inst.paused &&
          t >= loopB
        ) {
          inst.currentTime = loopA;
          if (voc) voc.currentTime = loopA;
          t = loopA;
        }
        currentTimeRef.current = t;

        // Keep optional vocal monitor locked to instrumental
        if (voc) {
          voc.volume = vocalMonitor ? 0.45 : 0.0;
          if (!inst.paused && Math.abs(voc.currentTime - t) > 0.08) {
            voc.currentTime = t;
          }
        }

        // Sample the ACTIVE target curve for the selected mode (Scale to Me vs Match Song)
        const targetNow = curve
          ? sampleTargetMidiAt(curve.timestamps, activeTargetMidi, t)
          : null;
        guideSynthRef.current?.update(targetNow, !inst.paused);

        // Live Mic YIN pitch detection (<20ms)
        if (micActive && micAnalyserRef.current && micBufRef.current && micCtxRef.current) {
          micAnalyserRef.current.getFloatTimeDomainData(micBufRef.current);
          const det = detectPitchYin(micBufRef.current, micCtxRef.current.sampleRate, {
            rmsGateDb,
            minHz: 80,
            maxHz: 1000,
          });

          let smoothedMidi: number | null = null;
          if (det.midi !== null) {
            const mb = medianBufRef.current;
            mb.push(det.midi);
            if (mb.length > 3) mb.shift();
            const sorted = [...mb].sort((a, b) => a - b);
            smoothedMidi = sorted[Math.floor(sorted.length / 2)];
            liveCurrentMidiRef.current = smoothedMidi;
            const centsError =
              targetNow !== null ? (smoothedMidi - targetNow) * 100 : null;
            liveTrailRef.current.push({
              time: t,
              midi: smoothedMidi,
              centsError,
            });
            if (liveTrailRef.current.length > 360) {
              liveTrailRef.current.splice(0, liveTrailRef.current.length - 360);
            }
          } else {
            medianBufRef.current = [];
            liveCurrentMidiRef.current = null;
          }

          if (ts - lastUiTick > 80) {
            setMicRmsDb(det.rmsDb);
            setLiveNoteLabel(smoothedMidi !== null ? midiToNoteName(smoothedMidi) : "—");
          }
        }

        if (ts - lastUiTick > 80) {
          setCurrentTime(t);
          lastUiTick = ts;
        }
      }

      rafId = requestAnimationFrame(tick);
    };

    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [curve, activeTargetMidi, loopA, loopB, loopEnabled, micActive, rmsGateDb, vocalMonitor]);

  // Toggle Play / Pause
  const togglePlay = async () => {
    const inst = instAudioRef.current;
    const voc = vocalsAudioRef.current;
    if (!inst) return;
    if (inst.paused) {
      if (loopEnabled && loopA !== null && loopB !== null && inst.currentTime < loopA) {
        inst.currentTime = loopA;
      }
      if (voc) {
        voc.currentTime = inst.currentTime;
        voc.volume = vocalMonitor ? 0.45 : 0.0;
        void voc.play().catch(() => {});
      }
      await inst.play();
      setIsPlaying(true);
    } else {
      inst.pause();
      voc?.pause();
      setIsPlaying(false);
    }
  };

  const handleSeek = (timeSec: number) => {
    const inst = instAudioRef.current;
    const voc = vocalsAudioRef.current;
    const clamped = Math.max(0, Math.min(selectedSong?.duration_sec ?? 0, timeSec));
    if (inst) inst.currentTime = clamped;
    if (voc) voc.currentTime = clamped;
    currentTimeRef.current = clamped;
    setCurrentTime(clamped);
    liveTrailRef.current = [];
  };

  // Start / Stop Live Mic Tracking (80–1000 Hz bandpass + AnalyserNode)
  const toggleMic = async () => {
    if (micActive) {
      micStreamRef.current?.getTracks().forEach((t) => t.stop());
      await micCtxRef.current?.close();
      micStreamRef.current = null;
      micCtxRef.current = null;
      micAnalyserRef.current = null;
      liveCurrentMidiRef.current = null;
      setMicActive(false);
      setLiveNoteLabel("—");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      const ctx = new AudioContext();
      const source = ctx.createMediaStreamSource(stream);

      // Phase 4: Vocal bandpass (80 Hz – 1000 Hz) to filter room noise / rumble
      const hp = ctx.createBiquadFilter();
      hp.type = "highpass";
      hp.frequency.value = 80;

      const lp = ctx.createBiquadFilter();
      lp.type = "lowpass";
      lp.frequency.value = 1000;

      const analyser = ctx.createAnalyser();
      analyser.fftSize = 2048;

      source.connect(hp);
      hp.connect(lp);
      lp.connect(analyser);

      micStreamRef.current = stream;
      micCtxRef.current = ctx;
      micAnalyserRef.current = analyser;
      micBufRef.current = new Float32Array(new ArrayBuffer(analyser.fftSize * 4));
      setMicActive(true);
      setErrorMsg(null);
    } catch (e) {
      setErrorMsg(
        e instanceof Error
          ? `Microphone error: ${e.message}`
          : "Could not access microphone"
      );
    }
  };

  // Phase 2: 8-second Comfort-Pitch Calibration
  const runCalibration = async () => {
    if (!selectedHash || calibrating) return;
    setErrorMsg(null);
    setCalibrating(true);
    setCalibCountdown(8);

    try {
      const wavBlob = await recordMicWav(8, (elapsed) => {
        setCalibCountdown(Math.max(0, Math.ceil(8 - elapsed)));
      });
      const res = await calibrateComfortPitch(selectedHash, wavBlob, {
        tuningId,
        chordsCsv,
        startSec: selectedSong?.opening_phrase?.start_sec,
        endSec: selectedSong?.opening_phrase?.end_sec,
        profileId: activeProfileId,
      });
      setCalibResult(res);
      setDeltaS(res.recommended_delta_s);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Calibration failed");
    } finally {
      setCalibrating(false);
      setCalibCountdown(0);
    }
  };

  // Phase 1: In-App Song Upload & Local htdemucs Ingestion
  const handleFileUpload = async (file: File) => {
    setErrorMsg(null);
    try {
      const job = await uploadAndIngestSong(file);
      setIngestJob(job);
      const poll = window.setInterval(async () => {
        try {
          const status = await pollIngestJob(job.job_id);
          setIngestJob(status);
          if (status.status === "completed" && status.song_hash) {
            window.clearInterval(poll);
            await refreshSongs(status.song_hash);
            window.setTimeout(() => setIngestJob(null), 2500);
          } else if (status.status === "failed") {
            window.clearInterval(poll);
            setErrorMsg(status.error || "Song ingestion failed");
          }
        } catch {
          window.clearInterval(poll);
        }
      }, 1500);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Upload failed");
    }
  };

  const originalCenterMidi = useMemo(() => {
    return curve?.stats?.median_midi ?? 60;
  }, [curve]);

  const origMedianNote = curve?.stats?.median_midi != null
    ? midiToNoteName(curve.stats.median_midi)
    : "—";
  const shiftedMedianNote = curve?.stats?.median_midi != null
    ? midiToNoteName(curve.stats.median_midi + deltaS)
    : "—";

  const harmony = curve?.harmony;
  const duration = selectedSong?.duration_sec ?? 0;

  return (
    <div className="app-shell">
      {/* Sidebar: Song Library & Ingestion */}
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">
            <AudioWaveform size={20} />
          </div>
          <div>
            <h1>ScaleToYou</h1>
            <span>Vocal &amp; Guitar Trainer</span>
          </div>
        </div>

        {/* Active Vocal Profile Switcher */}
        <div className="profile-switcher-card">
          <div className="profile-switcher-top">
            <span className="profile-switcher-label">
              <User size={13} /> Singer Profile
            </span>
            <button
              className="btn-icon-link"
              onClick={() => setProfileModalOpen(true)}
              title="Manage or re-calibrate vocal profiles"
            >
              <Settings size={13} />
              <span>Manage</span>
            </button>
          </div>

          {profiles.length > 0 ? (
            <>
              <select
                className="profile-select"
                value={activeProfileId ?? ""}
                onChange={async (e) => {
                  const nextId = e.target.value;
                  if (!nextId) return;
                  await activateProfile(nextId);
                  setActiveProfileId(nextId);
                  await refreshSongs();
                }}
              >
                {profiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.low_note}–{p.high_note})
                  </option>
                ))}
              </select>
              {activeProfile && (
                <div className="profile-range-sub">
                  Comfort center: <strong>{activeProfile.median_note}</strong>
                </div>
              )}
            </>
          ) : (
            <button
              className="btn btn-sm btn-active"
              style={{ width: "100%", justifyContent: "center" }}
              onClick={() => setProfileModalOpen(true)}
            >
              Set Up Voice Profile
            </button>
          )}
        </div>

        <input
          ref={fileInputRef}
          type="file"
          accept="audio/*,.mp3,.wav,.flac,.m4a,.ogg"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void handleFileUpload(f);
            e.target.value = "";
          }}
        />
        <button
          className="btn btn-primary upload-btn"
          onClick={() => fileInputRef.current?.click()}
          disabled={ingestJob?.status === "running"}
        >
          {ingestJob?.status === "running" ? (
            <>
              <Loader2 size={16} className="spin" />
              <span>Separating Stems...</span>
            </>
          ) : (
            <>
              <Upload size={16} />
              <span>Add / Ingest Song</span>
            </>
          )}
        </button>

        {ingestJob && (
          <div className={`ingest-banner status-${ingestJob.status}`}>
            <strong>{ingestJob.filename}</strong>
            <span>{ingestJob.stage}</span>
          </div>
        )}

        <div className="library-header">Cached Songs ({songs.length})</div>
        <div className="song-list">
          {songs.length === 0 ? (
            <div className="empty-library">
              Drop any song above (or run <code>ingest.py</code>) to separate vocals &amp;
              generate an unshifted karaoke track.
            </div>
          ) : (
            songs.map((s) => (
              <button
                key={s.song_hash}
                className={`song-item ${s.song_hash === selectedHash ? "active" : ""}`}
                onClick={() => setSelectedHash(s.song_hash)}
              >
                <div className="song-name" title={s.source_filename}>
                  <Music2 size={14} />
                  <span>{s.source_filename}</span>
                </div>
                <div className="song-meta">
                  <span>{formatTime(s.duration_sec)}</span>
                  <span>
                    {s.pitch_stats.median_note ?? "—"}
                    {s.settings?.delta_s
                      ? ` · ${s.settings.delta_s > 0 ? "+" : ""}${s.settings.delta_s}st`
                      : ""}
                  </span>
                </div>
              </button>
            ))
          )}
        </div>
      </aside>

      {/* Main Practice HUD */}
      <main className="main-hud">
        {errorMsg && (
          <div className="error-banner">
            <span>{errorMsg}</span>
            <button onClick={() => setErrorMsg(null)}>Dismiss</button>
          </div>
        )}

        {!selectedSong ? (
          <div className="welcome-card card">
            <AudioWaveform size={44} className="welcome-icon" />
            <h2>Practice Any Song in Your Natural Range</h2>
            <p>
              Upload a song from the sidebar to locally run <code>htdemucs</code> and extract its
              vocal pitch contour. Your karaoke backing track stays 100% unshifted and artifact-free,
              while only the visual pitch ribbon and guitar chords adapt to your voice.
            </p>
            <button
              className="btn btn-primary"
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload size={16} />
              <span>Choose an Audio File (.mp3 / .wav / .flac)</span>
            </button>
          </div>
        ) : (
          <>
            {/* Hidden unshifted audio elements */}
            <audio
              ref={instAudioRef}
              src={getAudioStemUrl(selectedSong.song_hash, "instrumental")}
              onEnded={() => setIsPlaying(false)}
              preload="auto"
            />
            <audio
              ref={vocalsAudioRef}
              src={getAudioStemUrl(selectedSong.song_hash, "vocals")}
              preload="auto"
            />

            {/* Top Bar: Practice Mode, Shift, Harmony Awareness & Calibration */}
            <section className="card shift-bar">
              <div className="shift-group">
                <span className="group-label">Practice Mode</span>
                <div className="mode-toggle" role="group" aria-label="Practice mode">
                  <button
                    className={`mode-btn ${practiceMode === "scale" ? "active" : ""}`}
                    onClick={() => setPracticeMode("scale")}
                    title="Follow your scaled comfort-range curve (green when matching your shifted melody)"
                  >
                    Scale to Me
                  </button>
                  <button
                    className={`mode-btn ${practiceMode === "match" ? "active-match" : ""}`}
                    onClick={() => setPracticeMode("match")}
                    title="Follow the original song's exact pitch (green only when matching the original singer)"
                  >
                    Match Song
                  </button>
                </div>
              </div>

              <div className="shift-group">
                <span className="group-label">Visual Curve Shift (Δs)</span>
                <div className="shift-controls">
                  <button className="btn btn-ghost" onClick={() => setDeltaS((d) => Math.max(-24, d - 12))}>
                    -12
                  </button>
                  <button className="btn btn-ghost" onClick={() => setDeltaS((d) => Math.max(-24, +(d - 1).toFixed(2)))}>
                    -1
                  </button>
                  <div className="delta-readout">
                    {deltaS > 0 ? `+${deltaS}` : deltaS} <span>st</span>
                  </div>
                  <button className="btn btn-ghost" onClick={() => setDeltaS((d) => Math.min(24, +(d + 1).toFixed(2)))}>
                    +1
                  </button>
                  <button className="btn btn-ghost" onClick={() => setDeltaS((d) => Math.min(24, d + 12))}>
                    +12
                  </button>
                  <button className="btn btn-subtle" onClick={() => setDeltaS(0)}>
                    Reset
                  </button>
                </div>
              </div>

              {harmony && (
                <div className="harmony-group">
                  <div className={`harmony-badge compat-${harmony.compatibility}`}>
                    {harmony.badge_label}
                  </div>
                  {harmony.snap_distance !== 0 && (
                    <button
                      className="btn btn-accent"
                      onClick={() => setDeltaS(harmony.nearest_consonant_shift)}
                      title={harmony.description}
                    >
                      <Sparkles size={14} />
                      <span>
                        Snap to {harmony.nearest_consonant_shift > 0 ? "+" : ""}
                        {harmony.nearest_consonant_shift} st
                      </span>
                    </button>
                  )}
                </div>
              )}

              <div className="calib-group">
                <button
                  className={`btn ${calibrating ? "btn-recording" : "btn-secondary"}`}
                  onClick={() => void runCalibration()}
                  disabled={calibrating}
                  title="Sing or hum the opening phrase for 8 seconds to auto-calibrate Δs"
                >
                  <Activity size={15} />
                  <span>
                    {calibrating
                      ? `Sing now... ${calibCountdown}s`
                      : "8s Comfort-Pitch Calibrate"}
                  </span>
                </button>
              </div>
            </section>

            {calibResult && (
              <div className="calib-toast">
                Calibrated! Your comfort median: <strong>{calibResult.user_vocal.median_note}</strong>{" "}
                vs. song opening: <strong>{calibResult.segment.orig_median_note}</strong> →{" "}
                <strong>
                  Δs = {calibResult.recommended_delta_s >= 0 ? "+" : ""}
                  {calibResult.recommended_delta_s} st
                </strong>{" "}
                (exact {calibResult.exact_delta_s >= 0 ? "+" : ""}
                {calibResult.exact_delta_s} st) · Guitar chords auto-updated:{" "}
                <strong>{calibResult.guitar.recommendation_summary}</strong>
              </div>
            )}

            {/* Centerpiece: 60fps Scrolling Pitch Ribbon */}
            <section className="card canvas-card">
              <div className="canvas-hud-top">
                <div className="song-title-pill">
                  <strong>{selectedSong.source_filename}</strong>
                  <span className="unshifted-tag">Karaoke Track: Original Key (Unshifted)</span>
                  <span className="range-shift-tag">
                    Vocal Center: <strong>{origMedianNote}</strong>
                    {deltaS !== 0 && (
                      <>
                        {" → "}
                        <strong className="shifted-note">{shiftedMedianNote}</strong>
                      </>
                    )}
                  </span>
                </div>
                <div className="live-stats">
                  <span className={`mic-pill ${micActive ? "on" : ""}`}>
                    Live Mic: <strong>{liveNoteLabel}</strong>
                  </span>
                  {micActive && (
                    <span className="rms-pill" title="Current microphone RMS level">
                      {Math.round(micRmsDb)} dB
                    </span>
                  )}
                </div>
              </div>

              <PitchCanvas
                practiceMode={practiceMode}
                timestamps={curve?.timestamps ?? []}
                originalMidi={curve?.original_midi ?? []}
                shiftedMidi={computedShiftedMidi}
                deltaS={deltaS}
                showGhostCurve={showOriginalGhost}
                currentTimeRef={currentTimeRef}
                liveTrailRef={liveTrailRef}
                liveCurrentMidiRef={liveCurrentMidiRef}
                originalCenterMidi={originalCenterMidi}
                loopA={loopA}
                loopB={loopB}
                loopEnabled={loopEnabled}
                onSeek={handleSeek}
              />

              {/* Transport + Tempo + Looper + Mic Controls */}
              <div className="transport-bar">
                <button className="btn btn-primary play-btn" onClick={() => void togglePlay()}>
                  {isPlaying ? <Pause size={18} /> : <Play size={18} />}
                </button>

                <div className="timeline-wrap">
                  <span className="time-label">{formatTime(currentTime)}</span>
                  <input
                    type="range"
                    min={0}
                    max={duration || 1}
                    step={0.05}
                    value={currentTime}
                    onChange={(e) => handleSeek(parseFloat(e.target.value))}
                    className="timeline-slider"
                  />
                  <span className="time-label">{formatTime(duration)}</span>
                </div>

                {/* A-B Phrase Looper */}
                <div className="looper-controls">
                  <button
                    className={`btn btn-sm ${loopA !== null ? "btn-active" : "btn-ghost"}`}
                    onClick={() => setLoopA(currentTime)}
                    title="Set Loop Start (A)"
                  >
                    A {loopA !== null ? formatTime(loopA) : ""}
                  </button>
                  <button
                    className={`btn btn-sm ${loopB !== null ? "btn-active" : "btn-ghost"}`}
                    onClick={() => {
                      setLoopB(currentTime);
                      if (loopA !== null && currentTime > loopA) setLoopEnabled(true);
                    }}
                    title="Set Loop End (B)"
                  >
                    B {loopB !== null ? formatTime(loopB) : ""}
                  </button>
                  <button
                    className={`btn btn-sm ${loopEnabled ? "btn-accent" : "btn-ghost"}`}
                    onClick={() => setLoopEnabled((v) => !v)}
                    disabled={loopA === null || loopB === null || loopB <= loopA}
                    title="Toggle A-B Loop"
                  >
                    <Repeat size={14} />
                  </button>
                </div>
              </div>

              <div className="utility-bar">
                <button
                  className={`btn btn-sm ${micActive ? "btn-emerald" : "btn-secondary"}`}
                  onClick={() => void toggleMic()}
                >
                  {micActive ? <Mic size={15} /> : <MicOff size={15} />}
                  <span>{micActive ? "Mic Tracking ON" : "Enable Live Mic"}</span>
                </button>

                <button
                  className={`btn btn-sm ${guideToneEnabled ? "btn-active" : "btn-ghost"}`}
                  onClick={() => setGuideToneEnabled((v) => !v)}
                  title="Soft synth playing the SHIFTED target melody to help lock onto intervals"
                >
                  <Volume2 size={15} />
                  <span>Shifted Guide Tone</span>
                </button>

                <button
                  className={`btn btn-sm ${showOriginalGhost ? "btn-active" : "btn-ghost"}`}
                  onClick={() => setShowOriginalGhost((v) => !v)}
                  title="Show dashed original vocal curve so you can see the exact visual shift"
                >
                  <span>Original Ghost Curve</span>
                </button>

                <button
                  className={`btn btn-sm ${vocalMonitor ? "btn-active" : "btn-ghost"}`}
                  onClick={() => setVocalMonitor((v) => !v)}
                  title="Blend in original vocals stem briefly for learning the phrasing"
                >
                  <Music2 size={15} />
                  <span>Orig. Vocals Monitor</span>
                </button>

                <label className="slider-control" title="Pitch-locked tempo (zero pitch shift)">
                  <Sliders size={14} />
                  <span>Tempo {Math.round(tempo * 100)}%</span>
                  <input
                    type="range"
                    min={0.7}
                    max={1.0}
                    step={0.05}
                    value={tempo}
                    onChange={(e) => setTempo(parseFloat(e.target.value))}
                  />
                </label>

                <label className="slider-control" title="RMS noise gate for microphone tracking">
                  <span>Gate {rmsGateDb} dB</span>
                  <input
                    type="range"
                    min={-65}
                    max={-20}
                    step={1}
                    value={rmsGateDb}
                    onChange={(e) => setRmsGateDb(parseInt(e.target.value, 10))}
                  />
                </label>
              </div>
            </section>

            {/* Independent Guitar Transposition & Auto-Detected Chords Panel */}
            <GuitarPanel
              tunings={tunings}
              tuningId={tuningId}
              onTuningChange={setTuningId}
              chordsCsv={chordsCsv}
              onChordsCsvChange={setChordsCsv}
              plan={guitarPlan}
              detectedChords={detectedChords}
              detectingChords={detectingChords}
              onRedetectChords={() => {
                if (!selectedHash) return;
                setDetectingChords(true);
                void getSongChords(selectedHash, true)
                  .then((ch) => {
                    setDetectedChords(ch);
                    if (ch.unique_chords.length > 0) {
                      setChordsCsv(ch.unique_chords.slice(0, 6).join(", "));
                    }
                  })
                  .catch((e) =>
                    setErrorMsg(e instanceof Error ? e.message : "Chord detection failed")
                  )
                  .finally(() => setDetectingChords(false));
              }}
              currentTime={currentTime}
            />
          </>
        )}
      </main>

      <ProfileModal
        open={profileModalOpen}
        onClose={() => setProfileModalOpen(false)}
        profiles={profiles}
        activeProfileId={activeProfileId}
        tunings={tunings}
        onProfilesChanged={async () => {
          await refreshProfiles(false);
          await refreshSongs();
        }}
      />
    </div>
  );
}
export default App;
