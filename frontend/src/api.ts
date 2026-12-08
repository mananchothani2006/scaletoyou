import type {
  CalibrationResult,
  DetectedChordsPayload,
  GuitarTranspositionPlan,
  HarmonicAnalysis,
  IngestJobStatus,
  PitchCurvePayload,
  SongSettings,
  SongSummary,
  TuningPreset,
  VocalProfile,
} from "./types";

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

// ---- Vocal Profiles ----
export async function listProfiles(): Promise<{
  profiles: VocalProfile[];
  active_profile_id: string | null;
}> {
  return jsonFetch("/api/profiles");
}

export async function createProfileManual(payload: {
  name: string;
  median_midi: number;
  low_midi: number;
  high_midi: number;
  preferred_tuning_id: string;
}): Promise<VocalProfile> {
  return jsonFetch<VocalProfile>("/api/profiles", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...payload,
      p10_midi: payload.low_midi + 2,
      p90_midi: payload.high_midi - 2,
      set_active: true,
    }),
  });
}

export async function calibrateProfileVoice(
  wavBlob: Blob,
  opts: { name: string; preferredTuningId: string; profileId?: string }
): Promise<{ profile: VocalProfile }> {
  const fd = new FormData();
  fd.append("audio", wavBlob, "profile_voice.wav");
  fd.append("name", opts.name);
  fd.append("preferred_tuning_id", opts.preferredTuningId);
  if (opts.profileId) fd.append("profile_id", opts.profileId);
  return jsonFetch("/api/profiles/calibrate", {
    method: "POST",
    body: fd,
  });
}

export async function activateProfile(profileId: string): Promise<VocalProfile> {
  return jsonFetch<VocalProfile>(`/api/profiles/${profileId}/activate`, {
    method: "POST",
  });
}

export async function deleteProfile(profileId: string): Promise<void> {
  await jsonFetch(`/api/profiles/${profileId}`, { method: "DELETE" });
}

// ---- Songs & Pitch Curves ----
export async function listSongs(): Promise<SongSummary[]> {
  const data = await jsonFetch<{ songs: SongSummary[] }>("/api/songs");
  return data.songs;
}

export async function getSong(
  songHash: string,
  profileId?: string | null
): Promise<SongSummary> {
  const qs = profileId ? `?profile_id=${encodeURIComponent(profileId)}` : "";
  return jsonFetch<SongSummary>(`/api/songs/${songHash}${qs}`);
}

export async function getPitchCurve(
  songHash: string,
  deltaS: number
): Promise<PitchCurvePayload> {
  return jsonFetch<PitchCurvePayload>(
    `/api/songs/${songHash}/pitch-curve?delta_s=${encodeURIComponent(deltaS)}`
  );
}

export async function getSongChords(
  songHash: string,
  force = false
): Promise<DetectedChordsPayload> {
  return jsonFetch<DetectedChordsPayload>(
    `/api/songs/${songHash}/chords${force ? "?force=true" : ""}`
  );
}

export function getAudioStemUrl(
  songHash: string,
  stem: "instrumental" | "vocals"
): string {
  return `/api/songs/${songHash}/audio/${stem}`;
}

export async function saveSongSettings(
  songHash: string,
  updates: Partial<SongSettings> & { profile_id?: string | null }
): Promise<SongSettings> {
  return jsonFetch<SongSettings>(`/api/songs/${songHash}/settings`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(updates),
  });
}

export async function uploadAndIngestSong(file: File): Promise<IngestJobStatus> {
  const fd = new FormData();
  fd.append("file", file);
  return jsonFetch<IngestJobStatus>("/api/songs/ingest", {
    method: "POST",
    body: fd,
  });
}

export async function pollIngestJob(jobId: string): Promise<IngestJobStatus> {
  return jsonFetch<IngestJobStatus>(`/api/jobs/${jobId}`);
}

export async function calibrateComfortPitch(
  songHash: string,
  wavBlob: Blob,
  opts: {
    tuningId: string;
    chordsCsv: string;
    startSec?: number;
    endSec?: number;
    profileId?: string | null;
  }
): Promise<CalibrationResult> {
  const fd = new FormData();
  fd.append("audio", wavBlob, "calibration.wav");
  fd.append("tuning_id", opts.tuningId);
  fd.append("chords_csv", opts.chordsCsv);
  if (opts.startSec !== undefined) fd.append("start_sec", String(opts.startSec));
  if (opts.endSec !== undefined) fd.append("end_sec", String(opts.endSec));
  if (opts.profileId) fd.append("profile_id", opts.profileId);
  return jsonFetch<CalibrationResult>(`/api/songs/${songHash}/calibrate`, {
    method: "POST",
    body: fd,
  });
}

export async function analyzeHarmony(deltaS: number): Promise<HarmonicAnalysis> {
  return jsonFetch<HarmonicAnalysis>(
    `/api/harmony/analyze?delta_s=${encodeURIComponent(deltaS)}`
  );
}

export async function listGuitarTunings(): Promise<TuningPreset[]> {
  const data = await jsonFetch<{ tunings: TuningPreset[] }>("/api/guitar/tunings");
  return data.tunings;
}

export async function transposeGuitar(
  deltaS: number,
  tuningId: string,
  chords: string[]
): Promise<GuitarTranspositionPlan> {
  return jsonFetch<GuitarTranspositionPlan>("/api/guitar/transpose", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      delta_s: deltaS,
      tuning_id: tuningId,
      chords,
    }),
  });
}
