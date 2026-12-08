/**
 * Low-latency (<20ms) real-time YIN pitch detector for vocal microphone tracking.
 * Includes RMS noise gate and 80 Hz – 1000 Hz vocal pitch range bounds.
 */

const NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];

export function hzToMidi(hz: number): number {
  return 69 + 12 * Math.log2(hz / 440);
}

export function midiToHz(midi: number): number {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

export function midiToNoteName(midi: number): string {
  if (!Number.isFinite(midi)) return "—";
  const rounded = Math.round(midi);
  const note = NOTE_NAMES[((rounded % 12) + 12) % 12];
  const octave = Math.floor(rounded / 12) - 1;
  return `${note}${octave}`;
}

export function computeRmsDb(buffer: Float32Array): number {
  let sum = 0;
  for (let i = 0; i < buffer.length; i++) {
    sum += buffer[i] * buffer[i];
  }
  const rms = Math.sqrt(sum / Math.max(buffer.length, 1));
  return 20 * Math.log10(Math.max(rms, 1e-7));
}

export interface PitchDetection {
  hz: number | null;
  midi: number | null;
  confidence: number;
  rmsDb: number;
}

/**
 * YIN fundamental frequency estimator operating on a 1024–2048 sample PCM buffer.
 */
export function detectPitchYin(
  buffer: Float32Array,
  sampleRate: number,
  options?: {
    rmsGateDb?: number;
    minHz?: number;
    maxHz?: number;
    threshold?: number;
  }
): PitchDetection {
  const rmsGateDb = options?.rmsGateDb ?? -45;
  const minHz = options?.minHz ?? 80;
  const maxHz = options?.maxHz ?? 1000;
  const threshold = options?.threshold ?? 0.15;

  const rmsDb = computeRmsDb(buffer);
  if (rmsDb < rmsGateDb) {
    return { hz: null, midi: null, confidence: 0, rmsDb };
  }

  const halfLen = Math.floor(buffer.length / 2);
  const minTau = Math.max(2, Math.floor(sampleRate / maxHz));
  const maxTau = Math.min(halfLen - 1, Math.ceil(sampleRate / minHz));

  if (minTau >= maxTau) {
    return { hz: null, midi: null, confidence: 0, rmsDb };
  }

  // Step 1 & 2: Difference function + Cumulative Mean Normalized Difference (CMND)
  const cmnd = new Float32Array(maxTau + 1);
  cmnd[0] = 1;
  let runningSum = 0;

  for (let tau = 1; tau <= maxTau; tau++) {
    let diff = 0;
    for (let i = 0; i < halfLen; i++) {
      const d = buffer[i] - buffer[i + tau];
      diff += d * d;
    }
    runningSum += diff;
    cmnd[tau] = runningSum > 0 ? (diff * tau) / runningSum : 1;
  }

  // Step 3: Absolute threshold search
  let bestTau = -1;
  for (let tau = minTau; tau <= maxTau; tau++) {
    if (cmnd[tau] < threshold) {
      while (tau + 1 <= maxTau && cmnd[tau + 1] < cmnd[tau]) {
        tau++;
      }
      bestTau = tau;
      break;
    }
  }

  if (bestTau === -1) {
    return { hz: null, midi: null, confidence: 0, rmsDb };
  }

  // Step 4: Parabolic interpolation for sub-sample precision
  let refinedTau = bestTau;
  if (bestTau > 1 && bestTau < maxTau) {
    const s0 = cmnd[bestTau - 1];
    const s1 = cmnd[bestTau];
    const s2 = cmnd[bestTau + 1];
    const denom = 2 * (2 * s1 - s2 - s0);
    if (Math.abs(denom) > 1e-9) {
      refinedTau = bestTau + (s2 - s0) / denom;
    }
  }

  const hz = sampleRate / refinedTau;
  if (hz < minHz || hz > maxHz || !Number.isFinite(hz)) {
    return { hz: null, midi: null, confidence: 0, rmsDb };
  }

  const confidence = Math.max(0, Math.min(1, 1 - cmnd[bestTau]));
  return {
    hz,
    midi: hzToMidi(hz),
    confidence,
    rmsDb,
  };
}
