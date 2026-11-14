/* Deterministic tracking tests with synthetic RGBA frames; no camera required. */
"use strict";
const assert = require("node:assert/strict");
const {PatchTracker} = require("../peekabot/demo/static/tracker.js");
const box = {x: 12, y: 10, width: 16, height: 16};
function frame(patches = [], brightness = 0) {
  const width = 64, height = 48, data = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < data.length; i += 4) { data[i] = data[i + 1] = data[i + 2] = 30 + brightness; data[i + 3] = 255; }
  for (const patch of patches) {
    for (let y = 0; y < patch.height; y++) for (let x = 0; x < patch.width; x++) {
      const i = ((patch.y + y) * width + patch.x + x) * 4;
      // Nonperiodic texture distinguishes this reference from uniform color.
      data[i] = 50 + (x * 71 + y * 31) % 130 + brightness;
      data[i + 1] = 40 + (x * 17 + y * 73) % 130 + brightness;
      data[i + 2] = 60 + (x * 53 + y * 11) % 130 + brightness;
    }
  }
  return {width, height, data};
}
const tracker = new PatchTracker();
tracker.initialize(frame([box]), box);
assert.equal(tracker.match(frame([box])).matched, true);
const moved = {...box, x: 36, y: 24};
const result = tracker.match(frame([moved]));
assert.equal(result.matched, true);
assert.deepEqual(result.bbox, moved);
assert.equal(tracker.match(frame([moved], 15)).matched, true);
assert.equal(tracker.match(frame([])).matched, false);
const ambiguous = tracker.match(frame([box, moved]));
assert.equal(ambiguous.matched, false);
assert.equal(ambiguous.reason, "ambiguous_match");
assert.equal(tracker.match(frame([moved])).matched, true); // Reference survived loss.
assert.throws(() => new PatchTracker().match(frame()), /Initialize/);
assert.throws(() => new PatchTracker().initialize(frame(), box), /distinctive/);
assert.throws(() => tracker.initialize(frame([box]), {...box, x: -1}), /Select/);
assert.throws(() => tracker.match({width: 640, height: 360, data: []}), /200/);
assert.throws(() => new PatchTracker({stride: 0}), /stride/);
assert.throws(() => new PatchTracker({threshold: 2}), /settings/);
console.log("Patch tracker: 14 checks passed (movement, brightness, occlusion, ambiguity and input validation)");
