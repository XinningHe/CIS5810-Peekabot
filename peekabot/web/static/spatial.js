/* Manual planar calibration UI. World measurements are never filled in for the
 * operator. This canvas is separate from the supplied recovery planner map. */
"use strict";
let spatialClickMode = null, spatialBasePoints = [], spatialScope = null;

/** Clear draft clicks when their camera/dimensions/stationarity no longer apply. */
function renderSpatial(data) {
  const p = data.pipeline, s = p?.spatial;
  const ready = p?.status === "running" && p.stationary && !p.frame_stale && p.image_size;
  const scope = p ? `${p.run_id}:${p.image_size}:${p.stationary}` : "off";
  if (scope !== spatialScope) {
    spatialClickMode = null; spatialBasePoints = [];
    element("floor-points").value = ""; element("floor-origin").value = "";
    spatialScope = scope;
  }
  for (const id of ["collect-floor", "apply-floor"]) element(id).disabled = !ready;
  for (const id of ["collect-base", "save-base", "feet-proxy", "behind-assumption"])
    element(id).disabled = !ready || !s?.available;
  element("feet-proxy").checked = !!s?.feet_proxy_enabled;
  element("behind-assumption").checked = !!s?.behind_assumption;
  element("spatial-status").textContent = s?.available ? "CALIBRATED FLOOR" : "UNCALIBRATED";
  element("spatial-summary").textContent = s?.available ?
    "Horizontal floor metres within the measured footprint. Camera ground position is operator supplied." :
    `Metric estimates unavailable (${s?.reason || "not calibrated"}). Keep the camera fixed and enter measured floor points.`;
  const obstacle = s?.obstacle;
  element("obstacle-summary").textContent = obstacle ?
    `${obstacle.measurement_id} · horizontal base range ${obstacle.horizontal_range_m.toFixed(3)} m` +
    (obstacle.base_width_m == null ? " · single floor point" : ` · marked base width ${obstacle.base_width_m.toFixed(3)} m`) : "No obstacle base marked.";
  const hypothesis = s?.conditional_occlusion;
  element("spatial-hypothesis").textContent = hypothesis ?
    (hypothesis.consistent === null ? "Conditional range unavailable: motion region or shadow leaves calibrated geometry." :
      hypothesis.consistent ? `IF behind this base AND within the heuristic motion region: horizontal range ≥ ${hypothesis.minimum_range_m.toFixed(3)} m. This does not establish occupancy.` :
        "The computed motion region and behind-base assumption do not overlap.") :
    `No hidden-person range claim. ${s?.proxy_reason || "Requires calibrated floor, prior feet proxy, loss and explicit behind-base assumption."}`;
  element("base-points").textContent = spatialBasePoints.length ? JSON.stringify(spatialBasePoints.map(p => p.map(v => Number(v.toFixed(1))))) : "No base points collected.";
  element("spatial-click-help").textContent = spatialClickMode ?
    `Video click mode: ${spatialClickMode}. Finish / cancel clicks to return to person enrollment.` : "Video clicks enroll a person.";
  element("calibration-fit").textContent = s?.calibration ?
    `Calibration ${s.calibration.id} · fit RMS ${s.calibration.fit_rms_m.toFixed(4)} m (training consistency, not independent accuracy). Episode: ${p.episode_id}` :
    "Fit residual is not independent accuracy. Keep tape-measured obstacle truth in a separate label file.";
  const canvas = element("floor-view"); canvas.hidden = !s?.available;
  if (s?.available) drawFloorView(canvas, s, !!p.frame_stale || p.status !== "running");
}

/** Scale browser clicks into original-image pixels, consuming calibration clicks. */
function handleSpatialClick(event, shown, canvas, rect) {
  // Closed experimental tools must never consume ordinary video selection.
  if (!element("advanced-floor").open) { spatialClickMode = null; return false; }
  if (!spatialClickMode) return false;
  if (!current.pipeline?.stationary || shown.run_id !== current.pipeline.run_id) return true;
  const point = [(event.clientX-rect.left)*canvas.width/rect.width, (event.clientY-rect.top)*canvas.height/rect.height];
  if (spatialClickMode === "floor") {
    try {
      const rows = JSON.parse(element("floor-points").value || "[]");
      if (!Array.isArray(rows) || rows.length >= 32) throw Error("Use at most 32 correspondences.");
      rows.push([...point, null, null]); element("floor-points").value = JSON.stringify(rows);
    } catch (error) { element("spatial-error").textContent = error.message; }
  } else if (spatialBasePoints.length < 2) spatialBasePoints.push(point);
  renderSpatial(current);
  return true;
}

/** Outline measured footprint and draft clicks in the exact displayed image. */
function drawSpatialImage(ctx, frame) {
  if (!element("advanced-floor").open) return;
  const polygon = frame.spatial?.calibration?.image_hull_px;
  ctx.strokeStyle = "#69b6ff"; ctx.fillStyle = "#69b6ff";
  if (polygon?.length) { ctx.beginPath(); ctx.moveTo(...polygon[0]); for (const p of polygon.slice(1)) ctx.lineTo(...p); ctx.closePath(); ctx.stroke(); }
  for (const [i,p] of spatialBasePoints.entries()) { ctx.beginPath(); ctx.arc(...p, 5, 0, Math.PI*2); ctx.stroke(); ctx.fillText(`base ${i+1}`, p[0]+6, p[1]); }
}

/** Preserve metric aspect ratio. Dynamic proxies are hidden on stale snapshots. */
function drawFloorView(canvas, s, stale) {
  const ctx = canvas.getContext("2d"), c = s.calibration;
  const all = [...c.floor_hull_m, c.camera_origin_m];
  const min = [0,1].map(i => Math.min(...all.map(p => p[i]))), max = [0,1].map(i => Math.max(...all.map(p => p[i])));
  const scale = Math.min((canvas.width-64)/Math.max(.01,max[0]-min[0]), (canvas.height-64)/Math.max(.01,max[1]-min[1]));
  const point = p => [32+(p[0]-min[0])*scale, canvas.height-32-(p[1]-min[1])*scale];
  ctx.clearRect(0,0,canvas.width,canvas.height);
  function polygon(points, color) {
    if (!points?.length) return;
    ctx.beginPath(); ctx.moveTo(...point(points[0])); for (const p of points.slice(1)) ctx.lineTo(...point(p));
    ctx.closePath(); ctx.fillStyle=color; ctx.fill(); ctx.strokeStyle=color; ctx.stroke();
  }
  function dot(p, color, label) { const q=point(p); ctx.beginPath(); ctx.arc(...q,5,0,Math.PI*2); ctx.fillStyle=color; ctx.fill(); ctx.fillText(label,q[0]+8,q[1]-8); }
  ctx.font="13px system-ui"; ctx.lineWidth=2;
  polygon(c.floor_hull_m,"#25445c");
  if (!stale) {
    polygon(s.possible_region_m,"#9d68ae");
    polygon(s.conditional_occlusion?.region_m,"#baa459");
    if (s.person_proxy_m) dot(s.person_proxy_m,"#e6a2ff","foot proxy / extrapolation");
  }
  if (s.obstacle) {
    const points=s.obstacle.base_points_m;
    ctx.beginPath(); ctx.moveTo(...point(points[0])); ctx.lineTo(...point(points.at(-1))); ctx.strokeStyle="#ffe29a"; ctx.stroke();
    for (const p of points) dot(p,"#ffe29a","base");
  }
  dot(c.camera_origin_m,"#fff","camera ground origin");
  ctx.fillText(`X ${min[0].toFixed(2)}…${max[0].toFixed(2)} m · Y ${min[1].toFixed(2)}…${max[1].toFixed(2)} m`,16,20);
}

/** Keep input errors visible without issuing a partial calibration command. */
async function spatialInput(operation) {
  element("spatial-error").textContent="";
  try { await operation(); } catch(error) { element("spatial-error").textContent=error.message; }
}
/** Closing advanced controls restores person selection without resetting measurements. */
element("advanced-floor").ontoggle = () => {
  if (!element("advanced-floor").open) {
    spatialClickMode = null; spatialBasePoints = [];
  }
  // Redraw the cached frame too, so paused video cannot retain hidden overlays.
  renderPipeline(current || {});
};
element("collect-floor").onclick = () => { spatialClickMode="floor"; renderSpatial(current); };
element("collect-base").onclick = () => { spatialClickMode="base"; spatialBasePoints=[]; renderSpatial(current); };
element("cancel-spatial").onclick = () => { spatialClickMode=null; renderSpatial(current); };
element("apply-floor").onclick = () => spatialInput(async () => {
  const points=JSON.parse(element("floor-points").value), origin=JSON.parse(element("floor-origin").value);
  if (!Array.isArray(points) || points.length < 4 || points.some(p => !Array.isArray(p) || p.length !== 4 || !p.every(Number.isFinite)) ||
      !Array.isArray(origin) || origin.length !== 2 || !origin.every(Number.isFinite)) throw Error("Enter at least four finite measured rows and the camera's measured ground X/Y. null is not a measurement.");
  const result = await pipelineCommand("floor",{points,image_size:current.pipeline.image_size,camera_origin:origin});
  if (result?.pipeline?.spatial?.available) { spatialClickMode=null; spatialBasePoints=[]; renderSpatial(current); }
});
element("save-base").onclick = () => spatialInput(async () => {
  const id=element("measurement-id").value.trim();
  if (!id || !spatialBasePoints.length) throw Error("Mark one or two base points and enter a unique measurement ID.");
  const result = await pipelineCommand("obstacle",{calibration_id:current.pipeline.spatial.calibration.id,pixels:spatialBasePoints,measurement_id:id});
  if (result?.pipeline?.spatial?.obstacle?.measurement_id === id) { spatialClickMode=null; spatialBasePoints=[]; renderSpatial(current); }
});
for (const id of ["feet-proxy","behind-assumption"]) element(id).onchange = () => pipelineCommand("spatial-assumptions",{
  feet_visible:element("feet-proxy").checked,assume_behind:element("behind-assumption").checked,
});
