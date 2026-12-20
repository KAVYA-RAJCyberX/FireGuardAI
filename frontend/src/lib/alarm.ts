// Web Audio API siren generator so audible alarms work immediately with no external audio assets.

class AudibleAlarm {
  private ctx: AudioContext | null = null;
  private timer: number | null = null;
  private active = false;

  start(): void {
    if (this.active) return;
    this.active = true;
    this.playBeep();
    this.timer = window.setInterval(() => this.playBeep(), 1200);
  }

  stop(): void {
    this.active = false;
    if (this.timer !== null) {
      window.clearInterval(this.timer);
      this.timer = null;
    }
  }

  isActive(): boolean {
    return this.active;
  }

  private playBeep(): void {
    try {
      if (!this.ctx) {
        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (!AudioCtx) return;
        this.ctx = new AudioCtx();
      }
      if (this.ctx.state === 'suspended') {
        this.ctx.resume().catch(() => {});
      }
      const now = this.ctx.currentTime;
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(880, now);
      osc.frequency.exponentialRampToValueAtTime(1240, now + 0.25);
      osc.frequency.exponentialRampToValueAtTime(880, now + 0.5);
      gain.gain.setValueAtTime(0.001, now);
      gain.gain.exponentialRampToValueAtTime(0.18, now + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.55);
      osc.connect(gain);
      gain.connect(this.ctx.destination);
      osc.start(now);
      osc.stop(now + 0.58);
    } catch {
      // Browser autoplay policies may block audio until first user gesture
    }
  }
}

export const audibleAlarm = new AudibleAlarm();
