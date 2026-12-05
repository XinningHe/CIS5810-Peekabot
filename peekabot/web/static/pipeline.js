/* Browser adapter for the real server-owned pipeline. No inference in JS.
 * Every drawn image, box, prediction, and selection shares one frame token. */
"use strict";
let displayedPipelineFrame = null;
let displayedPipelineImage = null;
let loadingFrameToken = null;

/** Encode a run-scoped resource URL without turning local paths into URLs. */
function pipelineResource(kind, token, runId) {
  return `/api/v1/pipeline/${kind}/${encodeURIComponent(token)}.jpg?run_id=${encodeURIComponent(runId)}`;
}

/** Draw exact-image pixel observations and predictions on the same canvas. */
function drawPipelineFrame(image, frame, epoch) {
  const canvas = element("video"), ctx = canvas.getContext("2d");
  canvas.width = image.naturalWidth;
  canvas.height = image.naturalHeight;
  ctx.drawImage(image, 0, 0);
  const identity = frame.identity;
  for (const track of frame.tracks) {
    const [x1, y1, x2, y2] = track.bbox_xyxy;
    const isSelected = !frame.frame_stale && identity?.status === "MATCH" &&
      track.track_id === identity.candidate_track_id && track.track_id === identity.bound_track_id;
    ctx.strokeStyle = isSelected ? "#ffe29a" : "#7ddbc4";
    ctx.lineWidth = 3;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    ctx.font = "20px system-ui";
    ctx.fillStyle = ctx.strokeStyle;
    ctx.fillText(`${isSelected ? "Selected person · " : ""}Track ${track.track_id}`, x1 + 4, Math.max(24, y1 - 8));
  }
  const prediction = frame.prediction;
  if (!frame.frame_stale && prediction?.coordinate_frame === "original_image_pixels" &&
      prediction.image_size[0] === canvas.width && prediction.image_size[1] === canvas.height) {
    ctx.strokeStyle = "#80cd8c"; ctx.lineWidth = 2;
    const trail = prediction.trail || [];
    for (let i = 1; i < trail.length; i++) {
      if (trail[i].t_ns - trail[i-1].t_ns <= 300000000 && trail[i].t_ns > trail[i-1].t_ns) {
        ctx.beginPath(); ctx.moveTo(...trail[i-1].center); ctx.lineTo(...trail[i].center); ctx.stroke();
      }
    }
    if (prediction.value) {
      ctx.strokeStyle = "#69b6ff"; ctx.fillStyle = "#69b6ff"; ctx.setLineDash([6,5]);
      ctx.beginPath(); ctx.moveTo(...prediction.value.center);
      for (const [i, f] of (prediction.forecasts || []).entries()) {
        ctx.lineTo(...f.center);
        ctx.fillText(`+${f.offset_s}s`, f.center[0]+5, f.center[1]+22*(i+1));
      }
      ctx.stroke(); ctx.setLineDash([]);
    }
  }
  if (!frame.frame_stale && prediction?.value && prediction.coordinate_frame === "original_image_pixels" &&
      prediction.image_size[0] === canvas.width && prediction.image_size[1] === canvas.height) {
    const [x, y] = prediction.value.center;
    ctx.strokeStyle = "#e6a2ff";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(x, y, prediction.value.search_radius_px, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x - 10, y); ctx.lineTo(x + 10, y);
    ctx.moveTo(x, y - 10); ctx.lineTo(x, y + 10); ctx.stroke();
  }
  displayedPipelineFrame = { ...frame, epoch };
  displayedPipelineImage = image;
  if (typeof drawSpatialImage === "function") drawSpatialImage(ctx, frame);
  canvas.hidden = false;
  element("video-empty").hidden = true;
}

/** Metadata is shown even while a slow/expired JPEG is being retried. */
function renderPipeline(data) {
  const p = data.pipeline;
  if (typeof renderDepth === "function") renderDepth(data);
  if (typeof renderSpatial === "function") renderSpatial(data);
  const running = p?.status === "running";
  const occupied = p && ["starting", "running", "stopping"].includes(p.status);
  const sourceLabel = p?.model_metadata?.test_fixture ? "SYNTHETIC TEST FIXTURE" : "REAL PIPELINE";
  element("runtime-mode").textContent = p ? `${sourceLabel} · ${p.source} · server-owned capture` :
    `${data.mode === "simulation" ? "MAP SIMULATION" : "EXTERNAL REST"} · no real camera pipeline running`;
  element("pipeline-status").textContent = p ? p.status.toUpperCase() : "NOT STARTED";
  element("pipeline-start").disabled = !!occupied;
  element("pipeline-stop").disabled = !occupied || p.status === "stopping";
  element("pipeline-clear").disabled = !running || !data.target_id;
  for (const id of ["source-kind", "camera-index", "recording-path", "checkpoint", "inference-device", "motion-policy"])
    element(id).disabled = !!occupied;
  if (occupied) element("motion-policy").value = p.motion_policy || p.prediction?.policy || "gap_tolerant";
  element("camera-moving").disabled = !running;
  element("camera-stationary").disabled = !running;
  element("pipeline-error").textContent = p?.error || "";
  element("target-summary").textContent = data.target_id && p ?
    (running ? "Selected person enrolled" : "Last selection · pipeline paused") : "No person enrolled";
  const identity = p?.identity;
  element("target-binding").textContent = p && data.target_id ?
    `Approved tracker ID: ${identity?.bound_track_id ?? "awaiting next observation"} · selected gallery ${data.target_id.slice(-8)}` :
    "Click a current video box after starting the camera.";
  element("identity-status").textContent = p && !running ? "NO LIVE EVIDENCE" : p?.frame_stale ? "STALE FRAME" :
    identity?.status || (data.target_id && p ? "AWAITING FRAME" : "NOT ENROLLED");
  const pending = identity?.status === "MATCH" && identity.candidate_track_id !== identity.bound_track_id;
  element("identity-reason").textContent = p?.frame_stale ? "No fresh video. The last identity result is not current confirmation." :
    pending ? `Appearance matches the selected person. Tracker rebinding is pending for track ${identity.candidate_track_id}.` :
    identity?.unknown_reason || identity?.error_message || (identity ?
      (identity.rebind_approved ? "New tracker binding approved by the verifier." :
        identity.status === "MATCH" ? `Current appearance matches; tracker binding ID ${identity.bound_track_id} is approved.` : "Appearance does not match the selected gallery.") :
      "A tracker ID alone does not prove identity.");
  const score = value => Number.isFinite(value) ? value.toFixed(3) : "—";
  element("identity-scores").textContent = identity ?
    `Best similarity: ${score(identity.best_similarity)} · runner-up: ${score(identity.second_best_similarity)} · gallery: ${identity.gallery_size}` :
    "No appearance comparisons yet.";
  const prediction = p?.frame_stale ? null : p?.prediction?.value;
  element("prediction-summary").textContent = prediction ?
    `Center (${prediction.center.map(v => v.toFixed(1)).join(", ")}) px · velocity (${prediction.velocity_px_s.map(v => v.toFixed(1)).join(", ")}) px/s` :
    "No current prediction: awaiting verified observations, camera moving, or estimate expired.";
  element("prediction-details").textContent = prediction ?
    `${p.prediction.policy || "baseline"} · gap ${prediction.seconds_missing.toFixed(2)} s · ${p.prediction.reason || "baseline"} · ${p.prediction.sample_count ?? "?"} fit samples · heuristic search radius ${prediction.search_radius_px.toFixed(1)} px` :
    `Reason: ${p?.prediction?.reason || "no verified history"}. Pixel forecast unavailable.`;
  element("stationary-summary").textContent = p?.stationary ?
    "Operator declares camera stationary. Declare motion before moving it." :
    "Prediction disabled until the camera is declared stationary.";
  const reference = element("reference");
  reference.hidden = !p?.reference_token;
  if (p?.reference_token) {
    const url = pipelineResource("reference", p.reference_token, p.run_id);
    if (reference.getAttribute("src") !== url) reference.src = url;
  } else reference.removeAttribute("src");
  element("episode-summary").textContent = p ? `Shared system log: ${p.episode_file}` :
    "A new system metadata log is created on each Start.";
  element("episode-download").hidden = !p;
  if (p) element("episode-download").href = `/api/v1/pipeline/episode?run_id=${encodeURIComponent(p.run_id)}`;
  if (!p || !running || !p.frame_token) {
    displayedPipelineFrame = null;
    displayedPipelineImage = null;
    loadingFrameToken = null;
    element("video").hidden = true;
    element("video-empty").hidden = false;
    element("video-empty").textContent = p ? (p.error || `${p.status}: waiting for an available video frame.`) :
      "Camera is off. Start the real pipeline; map simulation produces no video evidence.";
    return;
  }
  element("video-caption").textContent = `Frame ${p.frame_id} · ${p.image_size?.join(" × ")} · detector ${p.detector_status} · updated ${(p.frame_age_s || 0).toFixed(1)} s ago · click a person to enroll`;
  if (!data.target_id) element("instruction").textContent = "Click a person in the live video to enroll";
  if (displayedPipelineFrame?.frame_token === p.frame_token) {
    drawPipelineFrame(displayedPipelineImage, p, data.epoch);
    return;
  }
  if (loadingFrameToken === p.frame_token) return;
  const token = p.frame_token, run = p.run_id, epoch = data.epoch;
  loadingFrameToken = token;
  const image = new Image();
  image.onload = () => {
    // A delayed request may finish after Stop, clear, selection, or a new run.
    if (current?.pipeline?.run_id === run && current.epoch === epoch &&
        current.pipeline.frame_token === token && current.pipeline.status === "running")
      drawPipelineFrame(image, current.pipeline, epoch);
    if (loadingFrameToken === token) loadingFrameToken = null;
  };
  image.onerror = () => { if (loadingFrameToken === token) loadingFrameToken = null; };
  image.src = pipelineResource("frames", token, run);
}

/** Commands carry both run and target-generation tokens; no blind retries. */
function pipelineCommand(action, extra = {}) {
  const p = current?.pipeline;
  if (!p) return Promise.resolve();
  return command(() => request(`/api/v1/pipeline/${action}`,
    { run_id: p.run_id, epoch: current.epoch, ...extra }));
}

element("source-kind").onchange = () => {
  const recorded = element("source-kind").value === "video";
  element("recording-field").hidden = !recorded;
  element("camera-field").hidden = recorded;
};
element("pipeline-start").onclick = () => command(() => request("/api/v1/pipeline/start", {
  epoch: current.epoch, source: element("source-kind").value,
  camera: Number(element("camera-index").value), video_path: element("recording-path").value,
  checkpoint: element("checkpoint").value, device: element("inference-device").value,
  motion_policy: element("motion-policy").value || "gap_tolerant",
  stationary: false,
}));
element("pipeline-stop").onclick = () => pipelineCommand("stop");
element("pipeline-clear").onclick = () => pipelineCommand("clear");
element("camera-moving").onclick = () => pipelineCommand("stationary", { stationary: false });
element("camera-stationary").onclick = () => pipelineCommand("stationary", { stationary: true });
element("video").onclick = event => {
  const shown = displayedPipelineFrame;
  if (!shown || shown.frame_stale || shown.run_id !== current.pipeline?.run_id || shown.epoch !== current.epoch) return;
  const canvas = element("video"), rect = canvas.getBoundingClientRect();
  if (typeof handleDepthClick === "function" && handleDepthClick(event, shown, canvas, rect)) return;
  if (typeof handleSpatialClick === "function" && handleSpatialClick(event, shown, canvas, rect)) return;
  const x = (event.clientX - rect.left) * canvas.width / rect.width;
  const y = (event.clientY - rect.top) * canvas.height / rect.height;
  const candidates = shown.tracks.filter(t => t.bbox_xyxy[0] <= x && x < t.bbox_xyxy[2] &&
    t.bbox_xyxy[1] <= y && y < t.bbox_xyxy[3]);
  candidates.sort((a, b) => (a.bbox_xyxy[2] - a.bbox_xyxy[0]) * (a.bbox_xyxy[3] - a.bbox_xyxy[1]) -
    (b.bbox_xyxy[2] - b.bbox_xyxy[0]) * (b.bbox_xyxy[3] - b.bbox_xyxy[1]));
  if (candidates.length) return pipelineCommand("enroll", { frame_token: shown.frame_token, track_id: candidates[0].track_id });
};
