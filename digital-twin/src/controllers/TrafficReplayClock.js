export class TrafficReplayClock {
  constructor(durationMs = 0, now = () => performance.now()) {
    this.durationMs = Math.max(0, Number(durationMs) || 0);
    this.now = now;
    this.timeMs = 0;
    this.rate = 1;
    this.playing = false;
    this.lastNow = null;
  }

  play() {
    if (this.timeMs >= this.durationMs) {
      this.timeMs = 0;
      this.lastNow = this.now();
    }
    this.playing = true;
  }

  pause() {
    this.tick();
    this.playing = false;
    this.lastNow = null;
  }

  setRate(rate) {
    if (![0.5, 1, 2, 4].includes(rate)) throw new RangeError('Replay rate must be 0.5, 1, 2 or 4');
    this.tick();
    this.rate = rate;
  }

  seek(timeMs) {
    const value = Number(timeMs);
    this.timeMs = Number.isFinite(value) ? Math.min(this.durationMs, Math.max(0, value)) : this.timeMs;
    this.lastNow = this.playing ? this.now() : null;
    return this.timeMs;
  }

  setDuration(durationMs) {
    this.pause();
    this.durationMs = Math.max(0, Number(durationMs) || 0);
    this.timeMs = 0;
  }

  tick(nowValue = this.now()) {
    if (!this.playing) return false;
    if (this.lastNow === null) { this.lastNow = nowValue; return true; }
    const elapsed = Math.max(0, nowValue - this.lastNow);
    this.lastNow = nowValue;
    const previous = this.timeMs;
    this.timeMs = Math.min(this.durationMs, previous + elapsed * this.rate);
    if (this.timeMs >= this.durationMs) {
      this.playing = false;
      this.lastNow = null;
    }
    return this.timeMs !== previous;
  }
}
