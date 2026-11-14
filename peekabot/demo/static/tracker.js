/* Pure fixed-reference patch matching; no browser, network or model dependency.
 * Inputs: RGBA ImageData and a selected rectangle in that image's coordinates.
 * Output: {matched, bbox, score, runnerUp, reason}. This is an appearance proxy,
 * not general person re-identification. Reference features never update on loss.
 */
"use strict";
(function (root) {
  const GRID = 8;
  const FEATURES = GRID * GRID * 3;

  /** Input: image/rectangle. Output: 8×8 RGB feature samples, without resizing. */
  function features(image, box) {
    const result = new Float64Array(FEATURES);
    let index = 0;
    for (let y = 0; y < GRID; y++) {
      for (let x = 0; x < GRID; x++) {
        const px = Math.min(image.width - 1, Math.floor(box.x + (x + .5) * box.width / GRID));
        const py = Math.min(image.height - 1, Math.floor(box.y + (y + .5) * box.height / GRID));
        const offset = (py * image.width + px) * 4;
        for (let channel = 0; channel < 3; channel++) result[index++] = image.data[offset + channel];
      }
    }
    return result;
  }

  /** Input: two boxes. Output: IoU used to distinguish separate competitors. */
  function overlap(a, b) {
    const w = Math.max(0, Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x));
    const h = Math.max(0, Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y));
    const intersection = w * h;
    return intersection / (a.width * a.height + b.width * b.height - intersection);
  }

  class PatchTracker {
    /** Configure correlation threshold and minimum gap to a separate match. */
    constructor({threshold = .90, ambiguityMargin = .04, stride = 2} = {}) {
      if (!(threshold > 0 && threshold <= 1 && ambiguityMargin >= 0 && ambiguityMargin <= 1)) {
        throw new Error("Invalid match settings");
      }
      if (!Number.isInteger(stride) || stride < 1) throw new Error("Invalid search stride");
      this.threshold = threshold;
      this.ambiguityMargin = ambiguityMargin;
      this.stride = stride;
      this.reference = null;
    }

    /** Save one immutable reference from a box at least 8×8 pixels in size.
     * Images are restricted to ≤200×120 so search stays suitable for a demo.
     * The UI supplies a 160×90 downsample and maps boxes back to live pixels. */
    initialize(image, box) {
      this._validateImage(image);
      if (!box || ![box.x, box.y, box.width, box.height].every(Number.isFinite) ||
          box.width < 8 || box.height < 8 || box.x < 0 || box.y < 0 ||
          box.x + box.width > image.width || box.y + box.height > image.height) {
        throw new Error("Select a region at least 32×32 pixels in the live feed");
      }
      const values = features(image, box);
      const mean = values.reduce((a, b) => a + b, 0) / FEATURES;
      const centered = values.map(value => value - mean);
      const norm = Math.sqrt(centered.reduce((a, b) => a + b * b, 0));
      if (norm / Math.sqrt(FEATURES) < 8) throw new Error("Select a more distinctive/textured region");
      this.reference = {centered, norm, box: {...box}, width: image.width, height: image.height};
    }

    /** Scan the current frame at three modest scales; reject ambiguous copies.
     * Positive correlation tolerates uniform brightness offsets. Motion,
     * rotation, severe scale changes and occlusion can still break matching. */
    match(image) {
      this._validateImage(image);
      if (!this.reference) throw new Error("Initialize a target before matching");
      const ref = this.reference;
      if (image.width !== ref.width || image.height !== ref.height) throw new Error("Frame dimensions changed");
      const candidates = [];
      for (const scale of [.85, 1, 1.15]) {
        const width = Math.max(8, Math.round(ref.box.width * scale));
        const height = Math.max(8, Math.round(ref.box.height * scale));
        const xs = [], ys = [];
        for (let x = 0; x <= image.width - width; x += this.stride) xs.push(x);
        for (let y = 0; y <= image.height - height; y += this.stride) ys.push(y);
        // Include the reference offset even when it falls between stride cells.
        if (ref.box.x <= image.width - width) xs.push(ref.box.x);
        if (ref.box.y <= image.height - height) ys.push(ref.box.y);
        for (const y of ys) for (const x of xs) {
          const box = {x, y, width, height};
          const values = features(image, box);
          let sum = 0, squared = 0, dot = 0;
          for (let i = 0; i < FEATURES; i++) {
            sum += values[i];
            squared += values[i] * values[i];
            dot += values[i] * ref.centered[i];
          }
          const variance = Math.max(0, squared - sum * sum / FEATURES);
          const score = variance > 1e-8 ? dot / (Math.sqrt(variance) * ref.norm) : 0;
          candidates.push({box, score: Math.max(-1, Math.min(1, score))});
        }
      }
      candidates.sort((a, b) => b.score - a.score);
      const best = candidates[0];
      if (!best) return {matched: false, bbox: null, score: 0, runnerUp: 0, reason: "no_candidates"};
      const other = candidates.find(candidate => overlap(candidate.box, best.box) < .2);
      const runnerUp = other ? other.score : -1;
      const confident = best.score >= this.threshold;
      const unique = best.score - runnerUp >= this.ambiguityMargin;
      return {
        matched: confident && unique, bbox: best.box, score: best.score, runnerUp,
        reason: !confident ? "weak_match" : !unique ? "ambiguous_match" : "matched",
      };
    }

    /** Reject malformed images or unbounded full-resolution search workloads. */
    _validateImage(image) {
      if (!image || !Number.isInteger(image.width) || !Number.isInteger(image.height) ||
          image.width < 8 || image.height < 8 || image.width > 200 || image.height > 120 ||
          !image.data || image.data.length !== image.width * image.height * 4) {
        throw new Error("Tracker expects an RGBA frame no larger than 200×120");
      }
    }
  }

  root.PeekabotPatchTracker = PatchTracker;
  if (typeof module !== "undefined" && module.exports) module.exports = {PatchTracker};
})(typeof globalThis !== "undefined" ? globalThis : this);
