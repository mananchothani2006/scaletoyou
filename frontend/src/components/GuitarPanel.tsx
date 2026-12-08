import React, { useMemo, useState } from "react";
import { Guitar, Loader2, RefreshCw, Sparkles } from "lucide-react";
import type {
  DetectedChordsPayload,
  GuitarTranspositionPlan,
  TuningPreset,
} from "../types";
import { ChordDiagram } from "./ChordDiagram";

interface GuitarPanelProps {
  tunings: TuningPreset[];
  tuningId: string;
  onTuningChange: (tuningId: string) => void;
  chordsCsv: string;
  onChordsCsvChange: (val: string) => void;
  plan: GuitarTranspositionPlan | null;
  detectedChords: DetectedChordsPayload | null;
  detectingChords: boolean;
  onRedetectChords: () => void;
  currentTime: number;
}

const NOTES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
const NOTE_INDEX: Record<string, number> = {
  C: 0, "B#": 0, "C#": 1, Db: 1, D: 2, "D#": 3, Eb: 3, E: 4, Fb: 4,
  F: 5, "E#": 5, "F#": 6, Gb: 6, G: 7, "G#": 8, Ab: 8, A: 9, "A#": 10, Bb: 10, B: 11, Cb: 11,
};

function quickTransposeChord(chord: string, semitones: number): string {
  const m = chord.trim().match(/^([A-G][#b]?)(.*)$/);
  if (!m) return chord;
  const idx = NOTE_INDEX[m[1]];
  if (idx === undefined) return chord;
  const next = NOTES_SHARP[((idx + semitones) % 12 + 12) % 12];
  return `${next}${m[2]}`;
}

export const GuitarPanel: React.FC<GuitarPanelProps> = ({
  tunings,
  tuningId,
  onTuningChange,
  chordsCsv,
  onChordsCsvChange,
  plan,
  detectedChords,
  detectingChords,
  onRedetectChords,
  currentTime,
}) => {
  const [voicingView, setVoicingView] = useState<"easiest_capo" | "no_capo">("easiest_capo");

  const activeShiftForTimeline = useMemo(() => {
    if (!plan) return 0;
    return voicingView === "easiest_capo"
      ? plan.easiest_capo.shape_shift
      : plan.no_capo_chord_shift;
  }, [plan, voicingView]);

  // Find live current & next chord from the auto-detected timeline
  const liveTimeline = useMemo(() => {
    const tl = detectedChords?.timeline ?? [];
    if (tl.length === 0) return { current: null, next: null };
    let idx = -1;
    for (let i = 0; i < tl.length; i++) {
      if (currentTime >= tl[i].start_sec && currentTime <= tl[i].end_sec) {
        idx = i;
        break;
      }
      if (tl[i].start_sec > currentTime) {
        return {
          current: null,
          next: quickTransposeChord(tl[i].chord, activeShiftForTimeline),
        };
      }
    }
    if (idx === -1) return { current: null, next: null };
    return {
      current: quickTransposeChord(tl[idx].chord, activeShiftForTimeline),
      next:
        idx + 1 < tl.length
          ? quickTransposeChord(tl[idx + 1].chord, activeShiftForTimeline)
          : null,
    };
  }, [detectedChords, currentTime, activeShiftForTimeline]);

  return (
    <section className="card guitar-panel">
      <div className="guitar-header">
        <div className="panel-title">
          <Guitar size={18} />
          <span>Guitar Chords &amp; Capo Optimizer (Unplugged Match)</span>
          {detectedChords && detectedChords.detected_key !== "N/A" && (
            <span className="detected-key-tag">
              Auto-Detected Key: {detectedChords.detected_key}
            </span>
          )}
        </div>

        <div className="guitar-header-right">
          {plan && (
            <div className="mode-toggle" role="group" aria-label="Guitar voicing mode">
              <button
                className={`mode-btn ${voicingView === "easiest_capo" ? "active" : ""}`}
                onClick={() => setVoicingView("easiest_capo")}
                title="Automatically picks the capo fret with the most easy open chord shapes"
              >
                <Sparkles size={12} style={{ marginRight: 4, verticalAlign: "-1px" }} />
                Easiest Capo ({plan.easiest_capo.capo_fret === 0 ? "No Capo" : `Fret ${plan.easiest_capo.capo_fret}`})
              </button>
              <button
                className={`mode-btn ${voicingView === "no_capo" ? "active-match" : ""}`}
                onClick={() => setVoicingView("no_capo")}
                title="Direct transposed chords with no capo"
              >
                No Capo ({plan.no_capo_chord_shift >= 0 ? "+" : ""}
                {plan.no_capo_chord_shift} st)
              </button>
            </div>
          )}

          <button
            className="btn btn-sm btn-ghost"
            onClick={onRedetectChords}
            disabled={detectingChords}
            title="Auto-detect chords from instrumental.wav"
          >
            {detectingChords ? (
              <Loader2 size={13} className="spin" />
            ) : (
              <RefreshCw size={13} />
            )}
            <span>{detectingChords ? "Detecting..." : "Auto-Detect"}</span>
          </button>
        </div>
      </div>

      {/* Live Synced Chord Strip */}
      {(liveTimeline.current || liveTimeline.next) && (
        <div className="live-chord-strip">
          <div className="live-chord-now">
            <span className="live-chord-label">NOW PLAYING</span>
            <strong>{liveTimeline.current ?? "—"}</strong>
          </div>
          <div className="live-chord-next">
            <span className="live-chord-label">NEXT</span>
            <strong>{liveTimeline.next ?? "—"}</strong>
          </div>
          {plan && voicingView === "easiest_capo" && plan.easiest_capo.capo_fret > 0 && (
            <span className="capo-reminder">
              Capo Fret {plan.easiest_capo.capo_fret} · Play these shapes
            </span>
          )}
        </div>
      )}

      <div className="guitar-controls">
        <label className="field">
          <span>Guitar Tuning</span>
          <select value={tuningId} onChange={(e) => onTuningChange(e.target.value)}>
            {tunings.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} — {t.strings}
              </option>
            ))}
          </select>
        </label>

        <label className="field field-grow">
          <span>Song Chords (auto-detected or edit manually)</span>
          <input
            type="text"
            value={chordsCsv}
            onChange={(e) => onChordsCsvChange(e.target.value)}
            placeholder="e.g. Am, F, C, G, G/B"
          />
        </label>
      </div>

      {plan && (
        <>
          <p className="guitar-summary">
            {voicingView === "easiest_capo"
              ? plan.easiest_capo.summary
              : plan.recommendation_summary}
          </p>

          {/* SVG Chord Diagrams Grid */}
          <div className="diagram-grid">
            {voicingView === "easiest_capo"
              ? plan.easiest_capo.chord_chart.map((row, idx) => (
                  <ChordDiagram
                    key={`${row.original}-${row.shape}-${idx}`}
                    chord={row.shape}
                    subtitle={`${row.original} → ${row.sounding}`}
                    isOpen={row.is_open}
                    isCurrent={liveTimeline.current === row.shape}
                  />
                ))
              : plan.chord_chart.map((row, idx) => (
                  <ChordDiagram
                    key={`${row.original}-${row.transposed}-${idx}`}
                    chord={row.transposed}
                    subtitle={`orig ${row.original}`}
                    isCurrent={liveTimeline.current === row.transposed}
                  />
                ))}
          </div>
        </>
      )}
    </section>
  );
};
