import { midiToHz } from "./yin";

/**
 * Optional soft sine/triangle guide synth that plays the SHIFTED target melody
 * on demand so the singer can lock onto non-octave harmony intervals over the
 * unshifted karaoke track.
 */
export class GuideSynth {
  private ctx: AudioContext | null = null;
  private osc: OscillatorNode | null = null;
  private gain: GainNode | null = null;
  private enabled = false;
  private volume = 0.12;

  private ensureInit(): void {
    if (this.ctx) return;
    const ctx = new AudioContext();
    const osc = ctx.createOscillator();
    const filter = ctx.createBiquadFilter();
    const gain = ctx.createGain();

    osc.type = "triangle";
    osc.frequency.value = 440;

    filter.type = "lowpass";
    filter.frequency.value = 1400;

    gain.gain.value = 0;

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(ctx.destination);
    osc.start();

    this.ctx = ctx;
    this.osc = osc;
    this.gain = gain;
  }

  setEnabled(enabled: boolean): void {
    this.enabled = enabled;
    if (enabled) {
      this.ensureInit();
      if (this.ctx?.state === "suspended") {
        void this.ctx.resume();
      }
    } else if (this.gain && this.ctx) {
      this.gain.gain.setTargetAtTime(0, this.ctx.currentTime, 0.025);
    }
  }

  update(targetMidi: number | null, isPlaying: boolean): void {
    if (!this.enabled || !this.ctx || !this.osc || !this.gain) return;
    const now = this.ctx.currentTime;
    if (!isPlaying || targetMidi === null || !Number.isFinite(targetMidi)) {
      this.gain.gain.setTargetAtTime(0, now, 0.03);
      return;
    }
    const hz = midiToHz(targetMidi);
    this.osc.frequency.setTargetAtTime(hz, now, 0.015);
    this.gain.gain.setTargetAtTime(this.volume, now, 0.025);
  }

  dispose(): void {
    try {
      this.osc?.stop();
      void this.ctx?.close();
    } catch {
      // ignore
    }
    this.ctx = null;
    this.osc = null;
    this.gain = null;
  }
}
