import { mean, type Features } from "./vision";

// Count observed time, rather than wall time: a stalled video cannot calibrate.
// Brief tracking gaps pause progress; a prolonged gap requires a fresh baseline.
export class Calibration {
  private samples: Features[] = [];
  private observedMs = 0;
  private lastSeen: number | null = null;
  private previousValid = false;
  private baseline: Features | null = null;

  update(features: Features, timestamp: number, channel: "face_visible" | "pose_visible", eligible = true) {
    if (this.baseline) return this.baseline;
    if (this.lastSeen !== null && timestamp - this.lastSeen > 1500) {
      this.samples = []; this.observedMs = 0; this.previousValid = false;
    }
    if (!features[channel] || !eligible) { this.previousValid = false; return null; }
    if (this.previousValid && this.lastSeen !== null) this.observedMs += Math.min(250, timestamp - this.lastSeen);
    this.lastSeen = timestamp; this.previousValid = true;
    this.samples.push(features);
    // Bound memory even on unusually fast cameras.
    if (this.samples.length > 120) this.samples.shift();
    if (this.observedMs >= 3000 && this.samples.length >= 15) this.baseline = mean(this.samples);
    return this.baseline;
  }

  progress() { return Math.min(100, Math.floor(this.observedMs / 30)); }
}
