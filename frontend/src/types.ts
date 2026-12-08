export interface PitchStats {
  total_frames: number;
  voiced_frames: number;
  voiced_ratio: number;
  median_midi: number | null;
  median_note: string | null;
  min_midi: number | null;
  max_midi: number | null;
  p10_midi: number | null;
  p90_midi: number | null;
}

export interface SongSettings {
  song_hash: string;
  delta_s: number;
  tuning_id: string;
  chords_csv: string;
  loop_a: number | null;
  loop_b: number | null;
  tempo: number;
  rms_gate_db: number;
  updated_at: string | null;
}

export interface VocalProfile {
  id: string;
  name: string;
  median_midi: number;
  median_note: string;
  p10_midi: number;
  p90_midi: number;
  low_midi: number;
  low_note: string;
  high_midi: number;
  high_note: string;
  preferred_tuning_id: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProfileMatch {
  profile_id: string;
  profile_name: string;
  auto_delta_s: number;
  effective_delta_s: number;
  is_overridden: boolean;
  exceeds_high: boolean;
  exceeds_low: boolean;
}

export interface SongSummary {
  song_hash: string;
  source_filename: string;
  sample_rate: number;
  duration_sec: number;
  created_at: string;
  pitch_stats: PitchStats;
  settings?: SongSettings;
  profile_match?: ProfileMatch | null;
  opening_phrase?: {
    start_sec: number;
    end_sec: number;
  };
}

export interface HarmonicAnalysis {
  delta_s: number;
  nearest_int_semitones: number;
  is_fractional: boolean;
  interval_name: string;
  compatibility: "zero_clash" | "consonant_harmony" | "thirds_sixths" | "custom_offset";
  badge_label: string;
  description: string;
  nearest_consonant_shift: number;
  snap_distance: number;
}

export interface PitchCurvePayload {
  song_hash: string;
  delta_s: number;
  sample_rate: number;
  hop_length: number;
  duration_sec: number;
  stats: PitchStats;
  harmony: HarmonicAnalysis;
  timestamps: number[];
  original_midi: (number | null)[];
  shifted_midi: (number | null)[];
}

export interface ChordTimelineEvent {
  start_sec: number;
  end_sec: number;
  chord: string;
}

export interface DetectedChordsPayload {
  extractor_version: number;
  duration_sec: number;
  detected_key: string;
  unique_chords: string[];
  timeline: ChordTimelineEvent[];
}

export interface TuningPreset {
  id: string;
  name: string;
  strings: string;
  offset_semitones: number;
}

export interface EasiestCapoRow {
  original: string;
  sounding: string;
  shape: string;
  is_open: boolean;
}

export interface EasiestCapoPlan {
  capo_fret: number;
  shape_shift: number;
  open_chord_count: number;
  total_chords: number;
  open_ratio: number;
  summary: string;
  chord_chart: EasiestCapoRow[];
}

export interface GuitarTranspositionPlan {
  delta_s: number;
  tuning: TuningPreset;
  capo_fret_for_original_shapes: number;
  no_capo_chord_shift: number;
  recommended_mode: "capo" | "no_capo_transpose" | "original";
  recommendation_summary: string;
  chord_chart: { original: string; transposed: string }[];
  easiest_capo: EasiestCapoPlan;
}

export interface CalibrationResult {
  segment: {
    start_sec: number;
    end_sec: number;
    orig_median_midi: number;
    orig_median_note: string;
    orig_voiced_frames: number;
  };
  user_vocal: {
    median_midi: number;
    median_note: string;
    p10_midi: number;
    p90_midi: number;
    voiced_frames: number;
    total_frames: number;
    voiced_ratio: number;
  };
  exact_delta_s: number;
  recommended_delta_s: number;
  harmony: HarmonicAnalysis;
  guitar: GuitarTranspositionPlan;
}

export interface IngestJobStatus {
  job_id: string;
  filename: string;
  status: "running" | "completed" | "failed";
  stage: string;
  song_hash: string | null;
  error: string | null;
  cache_hit?: boolean;
}
