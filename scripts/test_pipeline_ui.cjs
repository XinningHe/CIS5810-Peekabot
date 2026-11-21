/** Synthetic metadata/image tests of frame pairing, click scaling and UI guards.
 * Runs without npm dependencies. No real identity or rendering accuracy claim. */
"use strict";
const vm = require("node:vm"), fs = require("node:fs"), assert = require("node:assert/strict");
const elements = new Map(), images = [], calls = [], draws = [], arcs = [];
const ctx = new Proxy({
  drawImage: image => draws.push(image),
  arc: (...args) => arcs.push(args),
}, { get: (target, key) => target[key] || (() => {}), set: (target, key, value) => { target[key] = value; return true; } });
function element(id) {
  if (!elements.has(id)) elements.set(id, {
    textContent: "", value: "", hidden: false, disabled: false, attributes: {},
    getAttribute(name) { return this.attributes[name]; },
    removeAttribute(name) { delete this.attributes[name]; },
    getContext: () => ctx,
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 480, height: 320 }),
  });
  return elements.get(id);
}
class TestImage {
  constructor() { this.naturalWidth = 240; this.naturalHeight = 160; images.push(this); }
}
const sandbox = { element, Image: TestImage, console, Math, Number, Promise,
  current: null,
  command: async operation => operation(),
  request: async (path, body) => { calls.push({ path, body }); return {}; },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync("peekabot/web/static/pipeline.js", "utf8"), sandbox);
vm.runInContext(fs.readFileSync("peekabot/web/static/spatial.js", "utf8"), sandbox);
const make = token => ({ epoch: "selection-1", target_id: null, mode: "external", pipeline: {
  status: "running", run_id: "run-1", source: "webcam", frame_token: token, frame_id: 7,
  image_size: [240, 160], detector_status: "OK", stationary: true, episode_file: "synthetic.system.jsonl",
  tracks: [{ track_id: 1, bbox_xyxy: [20, 20, 100, 140] }],
  identity: { status: "MATCH", candidate_track_id: 7, bound_track_id: 1, best_similarity: .9, gallery_size: 1 },
  prediction: { coordinate_frame: "original_image_pixels", image_size: [240, 160], value: {
    center: [60, 80], velocity_px_s: [2, 0], search_radius_px: 25, seconds_missing: .1,
  } },
} });
function render(state) { sandbox.current = state; sandbox.renderPipeline(state); }
(async () => {
  render({ mode: "simulation", target_id: null });
  assert.equal(element("pipeline-status").textContent, "NOT STARTED");
  assert.equal(element("video").hidden, true);
  assert.match(element("spatial-summary").textContent, /Metric estimates unavailable/);
  assert.equal(element("floor-view").hidden, true);
  assert.equal(element("floor-origin").value, "");
  render(make("frame-1"));
  assert.equal(element("motion-policy").disabled, true);
  const oldImage = images.at(-1);
  render(make("frame-2"));
  const image = images.at(-1);
  oldImage.onload();
  assert.equal(draws.length, 0, "out-of-date JPEG must not draw over newer metadata");
  image.onload();
  assert.equal(draws.length, 1);
  assert.equal(element("video").width, 240);
  assert.equal(arcs.at(-1)[0], 60, "prediction remains in source pixels");
  assert.match(element("identity-reason").textContent, /rebinding.*pending/);
  await element("video").onclick({ clientX: 120, clientY: 160 });
  assert.equal(calls.at(-1).path, "/api/v1/pipeline/enroll");
  assert.equal(calls.at(-1).body.frame_token, "frame-2");
  assert.equal(calls.at(-1).body.track_id, 1);
  assert.equal(calls.at(-1).body.epoch, "selection-1");
  element("advanced-floor").open = true;
  await element("collect-floor").onclick();
  const count = calls.length;
  await element("video").onclick({ clientX: 120, clientY: 160 });
  assert.equal(calls.length, count, "calibration clicks cannot enroll");
  assert.equal(element("floor-points").value, "[[60,80,null,null]]");
  await element("apply-floor").onclick();
  assert.equal(calls.length, count, "unmeasured/null floor coordinates cannot calibrate");
  // Collapsing advanced tools restores the actual enrollment click route.
  element("advanced-floor").open = false;
  element("advanced-floor").ontoggle();
  await element("video").onclick({ clientX: 120, clientY: 160 });
  assert.equal(calls.at(-1).path, "/api/v1/pipeline/enroll");
  assert.match(element("spatial-click-help").textContent, /Video clicks enroll a person/);
  element("advanced-floor").open = true;
  await element("cancel-spatial").onclick();
  const calibrated = make("frame-2");
  calibrated.pipeline.spatial = { available:true, calibration:{id:"cal-1", camera_origin_m:[0,0],floor_hull_m:[[0,0],[4,0],[4,4],[0,4]],image_hull_px:[[0,0],[240,0],[240,160],[0,160]],fit_rms_m:0},
    obstacle:{measurement_id:"held-out",horizontal_range_m:1,base_width_m:null,base_points_m:[[0,1]]} };
  render(calibrated);
  assert.equal(element("floor-view").hidden, false);
  assert.match(element("obstacle-summary").textContent,/1.000 m/);
  assert.match(element("spatial-hypothesis").textContent,/No hidden-person range claim/);
  await element("collect-base").onclick();
  await element("video").onclick({clientX:120,clientY:160});
  element("measurement-id").value="held-out-2";
  await element("save-base").onclick();
  assert.equal(calls.at(-1).path,"/api/v1/pipeline/obstacle");
  assert.deepEqual(Array.from(calls.at(-1).body.pixels[0]),[60,80]);
  assert.equal(calls.at(-1).body.calibration_id,"cal-1");
  // Saved geometry survives closing, but draft marks and image overlays do not.
  element("advanced-floor").open = false;
  element("advanced-floor").ontoggle();
  assert.equal(element("base-points").textContent, "No base points collected.");
  assert.match(element("obstacle-summary").textContent, /1.000 m/);
  const closedArcs = arcs.length;
  sandbox.drawSpatialImage(ctx, calibrated.pipeline);
  assert.equal(arcs.length, closedArcs, "closed floor tools cannot paint draft marks");
  // Even before the asynchronous toggle event, a closed panel cannot eat clicks.
  element("collect-floor").onclick();
  assert.equal(sandbox.handleSpatialClick({}, calibrated.pipeline, {}, {}), false);
  const moving = make("frame-2");
  moving.pipeline.stationary = false;
  moving.pipeline.prediction = null;
  const arcCount = arcs.length;
  const drawCount = draws.length;
  render(moving);
  assert.equal(draws.length, drawCount + 1, "same frame must redraw to erase invalidated prediction");
  assert.equal(arcs.length, arcCount);
  const wrongSize = make("frame-3");
  wrongSize.pipeline.prediction.image_size = [999, 999];
  render(wrongSize); images.at(-1).onload();
  assert.equal(arcs.length, arcCount, "mismatched image prediction must not draw");
  const stale = make("frame-3"); stale.pipeline.frame_stale = true;
  render(stale);
  assert.equal(element("identity-status").textContent, "STALE FRAME");
  assert.equal(arcs.length, arcCount, "cached prediction must not be shown as current on a stale frame");
  const pending = make("frame-4"); render(pending);
  const late = images.at(-1);
  render({ ...make("frame-4"), pipeline: { ...make("frame-4").pipeline, status: "stopped", frame_token: null } });
  late.onload();
  assert.equal(element("video").hidden, true);
  const before = calls.length;
  await element("video").onclick({ clientX: 120, clientY: 160 });
  assert.equal(calls.length, before, "stopped/cleared video cannot enroll");
  console.log("PASS: frame-token pairing, pixel click scaling, binding status, prediction clearing, stop guards");
})().catch(error => { console.error(error); process.exitCode = 1; });
