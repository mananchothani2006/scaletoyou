import React from "react";

interface ChordShape {
  /** 6 strings low-E to high-E: -1 = muted (x), 0 = open, >0 = fret */
  frets: [number, number, number, number, number, number];
  baseFret?: number;
  barre?: number;
}

const CHORD_SHAPES: Record<string, ChordShape> = {
  // Major
  C: { frets: [-1, 3, 2, 0, 1, 0] },
  "C#": { frets: [-1, 4, 6, 6, 6, 4], baseFret: 4, barre: 4 },
  Db: { frets: [-1, 4, 6, 6, 6, 4], baseFret: 4, barre: 4 },
  D: { frets: [-1, -1, 0, 2, 3, 2] },
  "D#": { frets: [-1, 6, 8, 8, 8, 6], baseFret: 6, barre: 6 },
  Eb: { frets: [-1, 6, 8, 8, 8, 6], baseFret: 6, barre: 6 },
  E: { frets: [0, 2, 2, 1, 0, 0] },
  F: { frets: [1, 3, 3, 2, 1, 1], baseFret: 1, barre: 1 },
  "F#": { frets: [2, 4, 4, 3, 2, 2], baseFret: 2, barre: 2 },
  Gb: { frets: [2, 4, 4, 3, 2, 2], baseFret: 2, barre: 2 },
  G: { frets: [3, 2, 0, 0, 0, 3] },
  "G#": { frets: [4, 6, 6, 5, 4, 4], baseFret: 4, barre: 4 },
  Ab: { frets: [4, 6, 6, 5, 4, 4], baseFret: 4, barre: 4 },
  A: { frets: [-1, 0, 2, 2, 2, 0] },
  "A#": { frets: [-1, 1, 3, 3, 3, 1], baseFret: 1, barre: 1 },
  Bb: { frets: [-1, 1, 3, 3, 3, 1], baseFret: 1, barre: 1 },
  B: { frets: [-1, 2, 4, 4, 4, 2], baseFret: 2, barre: 2 },

  // Minor
  Cm: { frets: [-1, 3, 5, 5, 4, 3], baseFret: 3, barre: 3 },
  "C#m": { frets: [-1, 4, 6, 6, 5, 4], baseFret: 4, barre: 4 },
  Dbm: { frets: [-1, 4, 6, 6, 5, 4], baseFret: 4, barre: 4 },
  Dm: { frets: [-1, -1, 0, 2, 3, 1] },
  "D#m": { frets: [-1, 6, 8, 8, 7, 6], baseFret: 6, barre: 6 },
  Ebm: { frets: [-1, 6, 8, 8, 7, 6], baseFret: 6, barre: 6 },
  Em: { frets: [0, 2, 2, 0, 0, 0] },
  Fm: { frets: [1, 3, 3, 1, 1, 1], baseFret: 1, barre: 1 },
  "F#m": { frets: [2, 4, 4, 2, 2, 2], baseFret: 2, barre: 2 },
  Gbm: { frets: [2, 4, 4, 2, 2, 2], baseFret: 2, barre: 2 },
  Gm: { frets: [3, 5, 5, 3, 3, 3], baseFret: 3, barre: 3 },
  "G#m": { frets: [4, 6, 6, 4, 4, 4], baseFret: 4, barre: 4 },
  Abm: { frets: [4, 6, 6, 4, 4, 4], baseFret: 4, barre: 4 },
  Am: { frets: [-1, 0, 2, 2, 1, 0] },
  "A#m": { frets: [-1, 1, 3, 3, 2, 1], baseFret: 1, barre: 1 },
  Bbm: { frets: [-1, 1, 3, 3, 2, 1], baseFret: 1, barre: 1 },
  Bm: { frets: [-1, 2, 4, 4, 3, 2], baseFret: 2, barre: 2 },

  // Common 7ths / maj7 / sus
  C7: { frets: [-1, 3, 2, 3, 1, 0] },
  D7: { frets: [-1, -1, 0, 2, 1, 2] },
  E7: { frets: [0, 2, 0, 1, 0, 0] },
  G7: { frets: [3, 2, 0, 0, 0, 1] },
  A7: { frets: [-1, 0, 2, 0, 2, 0] },
  B7: { frets: [-1, 2, 1, 2, 0, 2] },
  Am7: { frets: [-1, 0, 2, 0, 1, 0] },
  Em7: { frets: [0, 2, 0, 0, 0, 0] },
  Dm7: { frets: [-1, -1, 0, 2, 1, 1] },
  Cmaj7: { frets: [-1, 3, 2, 0, 0, 0] },
  Fmaj7: { frets: [-1, -1, 3, 2, 1, 0] },
  Gmaj7: { frets: [3, 2, 0, 0, 0, 2] },
  Dmaj7: { frets: [-1, -1, 0, 2, 2, 2] },
  Amaj7: { frets: [-1, 0, 2, 1, 2, 0] },
};

function lookupShape(chordName: string): ChordShape | null {
  const base = chordName.trim().split("/")[0];
  if (CHORD_SHAPES[base]) return CHORD_SHAPES[base];
  // Fallback to root triad (major or minor)
  const m = base.match(/^([A-G][#b]?)(m)?/);
  if (!m) return null;
  const fallbackKey = `${m[1]}${m[2] ?? ""}`;
  return CHORD_SHAPES[fallbackKey] ?? null;
}

interface ChordDiagramProps {
  chord: string;
  subtitle?: string;
  isOpen?: boolean;
  isCurrent?: boolean;
}

export const ChordDiagram: React.FC<ChordDiagramProps> = ({
  chord,
  subtitle,
  isOpen,
  isCurrent,
}) => {
  const shape = lookupShape(chord);
  const baseFret = shape?.baseFret ?? 1;
  const frets = shape?.frets ?? [-1, -1, -1, -1, -1, -1];

  const padX = 16;
  const padTop = 20;
  const stringGap = 11;
  const fretGap = 13;
  const numFrets = 4;
  const gridW = stringGap * 5;
  const gridH = fretGap * numFrets;

  return (
    <div className={`diagram-card ${isCurrent ? "diagram-current" : ""}`}>
      <div className="diagram-head">
        <span className="diagram-name">{chord}</span>
        {isOpen !== undefined && (
          <span className={`open-dot ${isOpen ? "yes" : "barre"}`}>
            {isOpen ? "Open" : "Barre"}
          </span>
        )}
      </div>
      {subtitle && <div className="diagram-sub">{subtitle}</div>}

      <svg
        width={padX * 2 + gridW}
        height={padTop + gridH + 8}
        viewBox={`0 0 ${padX * 2 + gridW} ${padTop + gridH + 8}`}
        className="chord-svg"
      >
        {/* Nut or base fret label */}
        {baseFret === 1 ? (
          <line
            x1={padX}
            y1={padTop}
            x2={padX + gridW}
            y2={padTop}
            stroke="#e2e8f0"
            strokeWidth={3}
          />
        ) : (
          <text
            x={2}
            y={padTop + fretGap * 0.7}
            fill="#94a3b8"
            fontSize="9"
            fontFamily="ui-monospace, monospace"
          >
            {baseFret}fr
          </text>
        )}

        {/* Horizontal fret lines */}
        {Array.from({ length: numFrets + 1 }).map((_, f) => (
          <line
            key={`f-${f}`}
            x1={padX}
            y1={padTop + f * fretGap}
            x2={padX + gridW}
            y2={padTop + f * fretGap}
            stroke="rgba(148, 163, 184, 0.35)"
            strokeWidth={1}
          />
        ))}

        {/* Vertical string lines */}
        {Array.from({ length: 6 }).map((_, s) => (
          <line
            key={`s-${s}`}
            x1={padX + s * stringGap}
            y1={padTop}
            x2={padX + s * stringGap}
            y2={padTop + gridH}
            stroke="rgba(148, 163, 184, 0.45)"
            strokeWidth={1}
          />
        ))}

        {/* Barre bar */}
        {shape?.barre && (
          (() => {
            const relFret = shape.barre - baseFret + 1;
            const firstIdx = frets.findIndex((f) => f === shape.barre);
            const lastIdx = frets.lastIndexOf(shape.barre);
            if (firstIdx >= 0 && lastIdx > firstIdx && relFret >= 1 && relFret <= numFrets) {
              return (
                <rect
                  x={padX + firstIdx * stringGap - 4}
                  y={padTop + (relFret - 0.5) * fretGap - 4}
                  width={(lastIdx - firstIdx) * stringGap + 8}
                  height={8}
                  rx={4}
                  fill="#38bdf8"
                />
              );
            }
            return null;
          })()
        )}

        {/* Open / muted markers + finger dots */}
        {frets.map((fret, sIdx) => {
          const x = padX + sIdx * stringGap;
          if (fret === -1) {
            return (
              <text
                key={`m-${sIdx}`}
                x={x}
                y={padTop - 6}
                textAnchor="middle"
                fill="#64748b"
                fontSize="10"
              >
                ×
              </text>
            );
          }
          if (fret === 0) {
            return (
              <circle
                key={`o-${sIdx}`}
                cx={x}
                cy={padTop - 9}
                r={3}
                fill="none"
                stroke="#34d399"
                strokeWidth={1.4}
              />
            );
          }
          const relFret = fret - baseFret + 1;
          if (relFret < 1 || relFret > numFrets) return null;
          return (
            <circle
              key={`d-${sIdx}`}
              cx={x}
              cy={padTop + (relFret - 0.5) * fretGap}
              r={4}
              fill={isCurrent ? "#34d399" : "#38bdf8"}
            />
          );
        })}
      </svg>
    </div>
  );
};
