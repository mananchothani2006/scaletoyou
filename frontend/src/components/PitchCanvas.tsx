import React, { useEffect, useRef } from "react";
import { midiToNoteName } from "../audio/yin";

export type PracticeMode = "scale" | "match";

export interface LivePitchPoint {
  time: number;
  midi: number;
  centsError: number | null; // null if active target is unvoiced at this moment
}

interface PitchCanvasProps {
  practiceMode: PracticeMode;
  timestamps: number[];
  originalMidi: (number | null)[];
  shiftedMidi: (number | null)[];
  deltaS: number;
  showGhostCurve: boolean;
  currentTimeRef: React.MutableRefObject<number>;
  liveTrailRef: React.MutableRefObject<LivePitchPoint[]>;
  liveCurrentMidiRef: React.MutableRefObject<number | null>;
  originalCenterMidi: number;
  loopA: number | null;
  loopB: number | null;
  loopEnabled: boolean;
  onSeek: (timeSec: number) => void;
}

const PAST_WINDOW_SEC = 2.0;
const FUTURE_WINDOW_SEC = 3.0;
const TOTAL_WINDOW_SEC = PAST_WINDOW_SEC + FUTURE_WINDOW_SEC;
const BASE_MIDI_SPAN = 22;

function binarySearchTime(timestamps: number[], target: number): number {
  let lo = 0;
  let hi = timestamps.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (timestamps[mid] < target) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export function sampleTargetMidiAt(
  timestamps: number[],
  midiArr: (number | null)[],
  timeSec: number
): number | null {
  if (timestamps.length === 0) return null;
  const idx = binarySearchTime(timestamps, timeSec);
  if (idx <= 0) return midiArr[0] ?? null;
  if (idx >= timestamps.length) return midiArr[timestamps.length - 1] ?? null;
  const prev = midiArr[idx - 1];
  const curr = midiArr[idx];
  if (prev === null || curr === null) return curr ?? prev;
  const dt = timestamps[idx] - timestamps[idx - 1];
  if (dt <= 1e-6) return curr;
  const alpha = Math.max(0, Math.min(1, (timeSec - timestamps[idx - 1]) / dt));
  return prev + alpha * (curr - prev);
}

function centsColor(centsError: number | null): string {
  if (centsError === null) return "#a78bfa"; // violet when singing in unvoiced gap
  const absCents = Math.abs(centsError);
  if (absCents <= 35) return "#34d399"; // emerald green (in tune!)
  if (absCents <= 80) return "#fbbf24"; // amber (slightly flat/sharp)
  return "#f87171"; // coral red (off pitch)
}

function drawContourPath(
  ctx: CanvasRenderingContext2D,
  timestamps: number[],
  midiArr: (number | null)[],
  startIdx: number,
  endIdx: number,
  timeToX: (t: number) => number,
  midiToY: (m: number) => number,
  dotRadius: number
) {
  ctx.beginPath();
  let segLen = 0;
  let lastX = 0;
  let lastY = 0;
  const singleDots: [number, number][] = [];

  for (let i = startIdx; i <= endIdx; i++) {
    const m = midiArr[i];
    if (m === null || !Number.isFinite(m)) {
      if (segLen === 1) singleDots.push([lastX, lastY]);
      segLen = 0;
      continue;
    }
    const x = timeToX(timestamps[i]);
    const y = midiToY(m);
    if (segLen === 0) {
      ctx.moveTo(x, y);
      segLen = 1;
    } else {
      ctx.lineTo(x, y);
      segLen++;
    }
    lastX = x;
    lastY = y;
  }
  if (segLen === 1) singleDots.push([lastX, lastY]);
  ctx.stroke();

  if (singleDots.length > 0 && dotRadius > 0) {
    const prevFill = ctx.fillStyle;
    ctx.fillStyle = ctx.strokeStyle as string;
    for (const [dx, dy] of singleDots) {
      ctx.beginPath();
      ctx.arc(dx, dy, dotRadius, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = prevFill;
  }
}

export const PitchCanvas: React.FC<PitchCanvasProps> = ({
  practiceMode,
  timestamps,
  originalMidi,
  shiftedMidi,
  deltaS,
  showGhostCurve,
  currentTimeRef,
  liveTrailRef,
  liveCurrentMidiRef,
  originalCenterMidi,
  loopA,
  loopB,
  loopEnabled,
  onSeek,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const smoothedCenterRef = useRef<number>(originalCenterMidi);
  const smoothedSpanRef = useRef<number>(BASE_MIDI_SPAN);

  useEffect(() => {
    let rafId = 0;

    // Active target curve & optional ghost reference curve depend on practiceMode:
    // - "scale": follow shiftedMidi (your scaled comfort range), ghost = originalMidi
    // - "match": follow originalMidi (exact original song), ghost = shiftedMidi
    const activeMidi = practiceMode === "scale" ? shiftedMidi : originalMidi;
    const ghostMidi = practiceMode === "scale" ? originalMidi : shiftedMidi;

    const activeStroke = practiceMode === "scale" ? "#38bdf8" : "#818cf8";
    const activeGlow =
      practiceMode === "scale"
        ? "rgba(56, 189, 248, 0.72)"
        : "rgba(129, 140, 248, 0.72)";
    const activeCorridor =
      practiceMode === "scale"
        ? "rgba(56, 189, 248, 0.16)"
        : "rgba(129, 140, 248, 0.16)";

    const render = () => {
      const canvas = canvasRef.current;
      if (canvas) {
        const dpr = window.devicePixelRatio || 1;
        const rect = canvas.getBoundingClientRect();
        const width = Math.max(300, Math.floor(rect.width));
        const height = Math.max(240, Math.floor(rect.height));

        if (
          canvas.width !== Math.floor(width * dpr) ||
          canvas.height !== Math.floor(height * dpr)
        ) {
          canvas.width = Math.floor(width * dpr);
          canvas.height = Math.floor(height * dpr);
        }

        const ctx = canvas.getContext("2d");
        if (ctx) {
          ctx.save();
          ctx.scale(dpr, dpr);

          // Camera framing:
          // Keep both curves visible when deltaS != 0 and |deltaS| <= 14 so the
          // shift is immediately obvious; bias slightly toward the active target.
          const activeCenter =
            practiceMode === "scale"
              ? originalCenterMidi + deltaS
              : originalCenterMidi;
          const desiredCenter =
            showGhostCurve && deltaS !== 0 && Math.abs(deltaS) <= 14
              ? practiceMode === "scale"
                ? originalCenterMidi + deltaS * 0.58
                : originalCenterMidi + deltaS * 0.42
              : activeCenter;
          const desiredSpan =
            showGhostCurve && deltaS !== 0 && Math.abs(deltaS) <= 14
              ? Math.max(BASE_MIDI_SPAN, Math.abs(deltaS) + 14)
              : BASE_MIDI_SPAN;

          smoothedCenterRef.current +=
            (desiredCenter - smoothedCenterRef.current) * 0.14;
          smoothedSpanRef.current +=
            (desiredSpan - smoothedSpanRef.current) * 0.14;

          const centerMidi = smoothedCenterRef.current;
          const midiSpan = smoothedSpanRef.current;
          const minMidi = centerMidi - midiSpan / 2;
          const maxMidi = centerMidi + midiSpan / 2;

          const now = currentTimeRef.current;
          const tStart = now - PAST_WINDOW_SEC;
          const tEnd = now + FUTURE_WINDOW_SEC;

          const leftAxisW = 54;
          const plotW = width - leftAxisW;

          const timeToX = (t: number) =>
            leftAxisW + ((t - tStart) / TOTAL_WINDOW_SEC) * plotW;
          const midiToY = (m: number) =>
            height - ((m - minMidi) / (maxMidi - minMidi)) * height;

          // Background gradient
          const bgGrad = ctx.createLinearGradient(0, 0, 0, height);
          bgGrad.addColorStop(0, "#0b1120");
          bgGrad.addColorStop(1, "#0f172a");
          ctx.fillStyle = bgGrad;
          ctx.fillRect(0, 0, width, height);

          // A-B Loop highlight band
          if (loopEnabled && loopA !== null && loopB !== null && loopB > loopA) {
            const xA = Math.max(leftAxisW, timeToX(loopA));
            const xB = Math.min(width, timeToX(loopB));
            if (xB > xA) {
              ctx.fillStyle = "rgba(56, 189, 248, 0.08)";
              ctx.fillRect(xA, 0, xB - xA, height);
              ctx.strokeStyle = "rgba(56, 189, 248, 0.45)";
              ctx.lineWidth = 1.5;
              ctx.setLineDash([5, 4]);
              if (loopA >= tStart && loopA <= tEnd) {
                ctx.beginPath();
                ctx.moveTo(timeToX(loopA), 0);
                ctx.lineTo(timeToX(loopA), height);
                ctx.stroke();
              }
              if (loopB >= tStart && loopB <= tEnd) {
                ctx.beginPath();
                ctx.moveTo(timeToX(loopB), 0);
                ctx.lineTo(timeToX(loopB), height);
                ctx.stroke();
              }
              ctx.setLineDash([]);
            }
          }

          // Horizontal note gridlines
          const firstNote = Math.ceil(minMidi);
          const lastNote = Math.floor(maxMidi);
          ctx.font = "11px ui-monospace, SFMono-Regular, Menlo, monospace";
          ctx.textBaseline = "middle";

          for (let m = firstNote; m <= lastNote; m++) {
            const y = midiToY(m);
            const pc = ((m % 12) + 12) % 12;
            const isC = pc === 0;
            const isSharp =
              pc === 1 || pc === 3 || pc === 6 || pc === 8 || pc === 10;

            ctx.strokeStyle = isC
              ? "rgba(148, 163, 184, 0.28)"
              : isSharp
              ? "rgba(51, 65, 85, 0.22)"
              : "rgba(100, 116, 139, 0.16)";
            ctx.lineWidth = isC ? 1.2 : 1;
            ctx.beginPath();
            ctx.moveTo(leftAxisW, y);
            ctx.lineTo(width, y);
            ctx.stroke();
          }

          // Left axis piano-roll labels
          ctx.fillStyle = "rgba(15, 23, 42, 0.78)";
          ctx.fillRect(0, 0, leftAxisW, height);
          for (let m = firstNote; m <= lastNote; m++) {
            const pc = ((m % 12) + 12) % 12;
            const isSharp =
              pc === 1 || pc === 3 || pc === 6 || pc === 8 || pc === 10;
            if (!isSharp) {
              ctx.fillStyle = pc === 0 ? "#f8fafc" : "#94a3b8";
              ctx.fillText(midiToNoteName(m), 8, midiToY(m));
            }
          }
          ctx.strokeStyle = "rgba(148, 163, 184, 0.2)";
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(leftAxisW, 0);
          ctx.lineTo(leftAxisW, height);
          ctx.stroke();

          // Clip plot region
          ctx.save();
          ctx.beginPath();
          ctx.rect(leftAxisW, 0, plotW, height);
          ctx.clip();

          if (timestamps.length > 0 && activeMidi.length > 0) {
            const startIdx = Math.max(
              0,
              binarySearchTime(timestamps, tStart) - 2
            );
            const endIdx = Math.min(
              timestamps.length - 1,
              binarySearchTime(timestamps, tEnd) + 2
            );
            const corridorHalfPx = (0.35 / midiSpan) * height;

            // 0. Dashed Ghost Reference Curve (when deltaS != 0)
            if (showGhostCurve && deltaS !== 0 && ghostMidi.length > 0) {
              ctx.save();
              ctx.lineCap = "round";
              ctx.lineJoin = "round";
              ctx.setLineDash([6, 5]);
              ctx.strokeStyle = "rgba(251, 191, 36, 0.44)";
              ctx.lineWidth = 2.2;
              drawContourPath(
                ctx,
                timestamps,
                ghostMidi,
                startIdx,
                endIdx,
                timeToX,
                midiToY,
                1.5
              );
              ctx.setLineDash([]);
              ctx.restore();
            }

            // 1. ±35 cent in-tune corridor around the ACTIVE target curve
            ctx.lineCap = "round";
            ctx.lineJoin = "round";
            ctx.strokeStyle = activeCorridor;
            ctx.lineWidth = Math.max(11, corridorHalfPx * 2);
            drawContourPath(
              ctx,
              timestamps,
              activeMidi,
              startIdx,
              endIdx,
              timeToX,
              midiToY,
              0
            );

            // 2. Glowing ACTIVE target ribbon
            ctx.shadowColor = activeGlow;
            ctx.shadowBlur = 10;
            ctx.strokeStyle = activeStroke;
            ctx.lineWidth = 3.8;
            drawContourPath(
              ctx,
              timestamps,
              activeMidi,
              startIdx,
              endIdx,
              timeToX,
              midiToY,
              2.5
            );
            ctx.shadowBlur = 0;
          }

          // Live Mic Pitch Trail (colored vs ACTIVE target curve!)
          const trail = liveTrailRef.current;
          for (let i = 1; i < trail.length; i++) {
            const p0 = trail[i - 1];
            const p1 = trail[i];
            if (p1.time < tStart || p0.time > tEnd) continue;
            if (p1.time - p0.time > 0.2 || Math.abs(p1.midi - p0.midi) > 6) continue;
            ctx.strokeStyle = centsColor(p1.centsError);
            ctx.lineWidth = 4;
            ctx.lineCap = "round";
            ctx.beginPath();
            ctx.moveTo(timeToX(p0.time), midiToY(p0.midi));
            ctx.lineTo(timeToX(p1.time), midiToY(p1.midi));
            ctx.stroke();
          }

          // Playhead vertical line ("NOW")
          const playheadX = timeToX(now);
          ctx.strokeStyle = "rgba(248, 250, 252, 0.72)";
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.moveTo(playheadX, 0);
          ctx.lineTo(playheadX, height);
          ctx.stroke();

          // Visual shift connector between Active Target & Ghost Reference at playhead
          const targetNow = sampleTargetMidiAt(timestamps, activeMidi, now);
          const ghostNow = sampleTargetMidiAt(timestamps, ghostMidi, now);
          if (
            showGhostCurve &&
            deltaS !== 0 &&
            targetNow !== null &&
            ghostNow !== null
          ) {
            const yGhost = midiToY(ghostNow);
            const yTarget = midiToY(targetNow);
            ctx.strokeStyle = "rgba(251, 191, 36, 0.65)";
            ctx.lineWidth = 1.5;
            ctx.setLineDash([3, 3]);
            ctx.beginPath();
            ctx.moveTo(playheadX - 8, yGhost);
            ctx.lineTo(playheadX - 8, yTarget);
            ctx.stroke();
            ctx.setLineDash([]);

            const shiftText = `${deltaS > 0 ? "+" : ""}${deltaS} st`;
            ctx.font = "bold 10px ui-monospace, SFMono-Regular, Menlo, monospace";
            ctx.fillStyle = "#fde68a";
            ctx.fillText(shiftText, playheadX - 46, (yGhost + yTarget) / 2);
          }

          // Active target dot at playhead
          if (targetNow !== null && Number.isFinite(targetNow)) {
            const ty = midiToY(targetNow);
            ctx.fillStyle = activeStroke;
            ctx.beginPath();
            ctx.arc(playheadX, ty, 4.5, 0, Math.PI * 2);
            ctx.fill();
          }

          // Live mic cursor dot at playhead (graded strictly against targetNow)
          const liveMidi = liveCurrentMidiRef.current;
          if (liveMidi !== null && Number.isFinite(liveMidi)) {
            const cents =
              targetNow !== null ? (liveMidi - targetNow) * 100 : null;
            const col = centsColor(cents);
            const cy = midiToY(liveMidi);

            ctx.shadowColor = col;
            ctx.shadowBlur = 14;
            ctx.fillStyle = col;
            ctx.beginPath();
            ctx.arc(playheadX, cy, 6.5, 0, Math.PI * 2);
            ctx.fill();
            ctx.shadowBlur = 0;

            ctx.strokeStyle = "#0b1120";
            ctx.lineWidth = 2;
            ctx.stroke();

            const label =
              cents !== null
                ? `${midiToNoteName(liveMidi)} (${cents >= 0 ? "+" : ""}${Math.round(cents)}c)`
                : midiToNoteName(liveMidi);
            ctx.font = "bold 11px ui-monospace, SFMono-Regular, Menlo, monospace";
            const tw = ctx.measureText(label).width;
            const px = Math.min(width - tw - 18, playheadX + 12);
            const py = Math.max(16, Math.min(height - 16, cy));
            ctx.fillStyle = "rgba(15, 23, 42, 0.9)";
            ctx.fillRect(px - 6, py - 11, tw + 12, 22);
            ctx.strokeStyle = col;
            ctx.lineWidth = 1;
            ctx.strokeRect(px - 6, py - 11, tw + 12, 22);
            ctx.fillStyle = col;
            ctx.fillText(label, px, py);
          }

          ctx.restore(); // end plot clip

          // Time labels
          ctx.font = "11px ui-sans-serif, system-ui, sans-serif";
          ctx.fillStyle = "rgba(148, 163, 184, 0.75)";
          ctx.fillText("-2s", leftAxisW + 8, 14);
          ctx.fillText("NOW", timeToX(now) - 14, 14);
          ctx.fillText("+3s", width - 28, 14);

          // Mode & Curve Legend (bottom-right)
          const activeLabel =
            practiceMode === "scale"
              ? `━━ Target: Scaled (${deltaS > 0 ? "+" : ""}${deltaS} st)`
              : "━━ Target: Original Song";
          const ghostLabel =
            practiceMode === "scale"
              ? "--- Ghost: Original Song"
              : `--- Ghost: Comfort (${deltaS > 0 ? "+" : ""}${deltaS} st)`;

          const showLegendGhost = showGhostCurve && deltaS !== 0;
          const legendW = showLegendGhost ? 315 : 175;
          const legendX = width - legendW - 10;
          ctx.fillStyle = "rgba(15, 23, 42, 0.85)";
          ctx.fillRect(legendX, height - 28, legendW, 22);
          ctx.fillStyle = activeStroke;
          ctx.fillText(activeLabel, legendX + 8, height - 17);
          if (showLegendGhost) {
            ctx.fillStyle = "#fde68a";
            ctx.fillText(ghostLabel, legendX + 166, height - 17);
          }

          ctx.restore();
        }
      }
      rafId = requestAnimationFrame(render);
    };

    rafId = requestAnimationFrame(render);
    return () => cancelAnimationFrame(rafId);
  }, [
    practiceMode,
    timestamps,
    originalMidi,
    shiftedMidi,
    deltaS,
    showGhostCurve,
    currentTimeRef,
    liveTrailRef,
    liveCurrentMidiRef,
    originalCenterMidi,
    loopA,
    loopB,
    loopEnabled,
  ]);

  const handleClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const leftAxisW = 54;
    if (x < leftAxisW) return;
    const frac = (x - leftAxisW) / Math.max(rect.width - leftAxisW, 1);
    const clickedTime =
      currentTimeRef.current - PAST_WINDOW_SEC + frac * TOTAL_WINDOW_SEC;
    onSeek(Math.max(0, clickedTime));
  };

  return (
    <canvas
      ref={canvasRef}
      onClick={handleClick}
      className="pitch-canvas"
      title="Click anywhere on the pitch ribbon to seek"
    />
  );
};
