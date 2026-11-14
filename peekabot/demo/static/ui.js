/* UI adapter: top-view map, frozen reference and current host webcam.
 * Camera images remain in the browser; REST receives match evidence only.
 */
"use strict";
const byId = id => document.getElementById(id);
const map = byId("map"), live = byId("live"), saved = byId("saved"), video = byId("video");
const analysisCanvas = document.createElement("canvas");
analysisCanvas.width = 160; analysisCanvas.height = 90;
let snapshot = null, stream = null, tracker = null, selection = null, dragStart = null;
let generation = 0, cameraGeneration = 0, sequence = 0, lastMatch = null, commandTail = Promise.resolve();

/** Input: route/body. Output: JSON snapshot or actionable HTTP error. */
async function request(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: {"Content-Type": "application/json"},
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Request failed");
  return data;
}

/** Serialize operator commands; observation uploads use one in-flight request. */
function command(action) {
  commandTail = commandTail.then(async () => {
    byId("error").textContent = "";
    try { await action(); } catch (error) { byId("error").textContent = error.message; }
  });
  return commandTail;
}

/** Produce a clear placeholder when no actual frame exists. */
function placeholder(canvas, title, subtitle) {
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#0b1420"; ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#cbd9e8"; ctx.font = "20px system-ui"; ctx.fillText(title, 28, 160);
  ctx.fillStyle = "#9eb1c7"; ctx.font = "14px system-ui"; ctx.fillText(subtitle, 28, 190);
}

/** Stop evidence and release the camera; generation tokens cancel late replies. */
function stopCamera() {
  generation++; cameraGeneration++; tracker = null; lastMatch = null;
  if (stream) stream.getTracks().forEach(track => track.stop());
  stream = null; video.srcObject = null; selection = null;
  byId("camera-status").textContent = "Camera off";
  placeholder(live, "Webcam is off", "Start webcam, select an object, then press Track.");
  updateControls();
}

/** Initialize the desired host camera and reset backend into webcam mode. */
async function startCamera() {
  stopCamera();
  const token = cameraGeneration;
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("Open http://localhost:8000 or HTTPS for webcam access");
  const device = byId("camera-choice").value;
  const obtained = await navigator.mediaDevices.getUserMedia({
    video: {width:640, height:360, ...(device ? {deviceId:{exact:device}} : {})}, audio:false,
  });
  if (token !== cameraGeneration) { obtained.getTracks().forEach(track => track.stop()); return; }
  try {
    const scene = JSON.parse(byId("config").value);
    const state = await request("/api/v1/reset", {mode:"webcam", scene});
    if (token !== cameraGeneration) { obtained.getTracks().forEach(track => track.stop()); return; }
    stream = obtained; video.srcObject = stream;
    await video.play(); render(state);
    placeholder(saved, "No reference saved", "Drag a box in the live feed and press Track.");
    byId("saved-time").textContent = "No reference yet";
    const devices = await navigator.mediaDevices.enumerateDevices();
    const chosen = stream.getVideoTracks()[0].getSettings().deviceId;
    byId("camera-choice").replaceChildren();
    for (const item of devices.filter(item => item.kind === "videoinput")) {
      const option = document.createElement("option");
      option.value = item.deviceId; option.textContent = item.label || "Webcam";
      option.selected = item.deviceId === chosen; byId("camera-choice").appendChild(option);
    }
    byId("camera-status").textContent = "Live · drag to select";
    updateControls();
  } catch (error) {
    obtained.getTracks().forEach(track => track.stop()); stopCamera(); throw error;
  }
}

/** Freeze the selected object's frame and start fixed-reference patch matching. */
async function startTracking() {
  if (!snapshot) return;
  if (snapshot.mode === "simulation") {
    render(await request("/api/v1/select", {session:snapshot.epoch}));
    return;
  }
  if (!stream || !selection) throw new Error("Draw a box around an object first");
  analysisCanvas.getContext("2d").drawImage(video, 0, 0, 160, 90);
  const candidate = new PeekabotPatchTracker();
  candidate.initialize(analysisCanvas.getContext("2d").getImageData(0,0,160,90), {
    x:selection.x / 4, y:selection.y / 4, width:selection.width / 4, height:selection.height / 4,
  });
  const ctx = saved.getContext("2d");
  ctx.drawImage(video, 0, 0, 640, 360);
  ctx.strokeStyle = "#7ddbc4"; ctx.lineWidth = 3;
  ctx.strokeRect(selection.x, selection.y, selection.width, selection.height);
  byId("saved-time").textContent = new Date().toLocaleTimeString();
  byId("reference-info").textContent = "Frozen selection reference. It stays unchanged during loss and recovery.";
  generation++; tracker = null; lastMatch = null;
  // A fresh epoch prevents an old pending observation entering this selection.
  const scene = {...snapshot.scene, camera:snapshot.camera};
  render(await request("/api/v1/reset", {mode:"webcam", scene}));
  render(await request("/api/v1/select", {session:snapshot.epoch}));
  tracker = candidate; sequence = 0; selection = null;
  const token = generation;
  updateControls(); sendEvidence(token);
}

/** Search one low-resolution frame and upload its appearance-match decision. */
async function sendEvidence(token) {
  if (!stream || !tracker || token !== generation || snapshot?.mode !== "webcam") return;
  const epoch = snapshot.epoch;
  try {
    analysisCanvas.getContext("2d").drawImage(video, 0, 0, 160, 90);
    lastMatch = tracker.match(analysisCanvas.getContext("2d").getImageData(0,0,160,90));
    const state = await request("/api/v1/observations", {
      session:epoch, sequence:sequence++, target_confirmed:lastMatch.matched,
    });
    if (token !== generation || epoch !== snapshot.epoch) return;
    render(state);
    byId("match-status").textContent = `${lastMatch.reason.replaceAll("_", " ")} · score ${lastMatch.score.toFixed(2)} · alternate ${lastMatch.runnerUp.toFixed(2)}`;
  } catch (error) { if (token === generation) byId("error").textContent = error.message; }
  if (token === generation) setTimeout(() => sendEvidence(token), 150);
}

/** Show continuous live frames separately from the slower match/upload loop. */
function drawLive() {
  if (stream && video.readyState >= 2) {
    const ctx = live.getContext("2d"); ctx.drawImage(video, 0, 0, 640, 360);
    const box = selection || (lastMatch?.matched ? {
      x:lastMatch.bbox.x * 4, y:lastMatch.bbox.y * 4,
      width:lastMatch.bbox.width * 4, height:lastMatch.bbox.height * 4,
    } : null);
    if (box) {
      ctx.strokeStyle = selection ? "#ffe29a" : "#7ddbc4"; ctx.lineWidth = 3;
      ctx.strokeRect(box.x, box.y, box.width, box.height);
    }
  }
  requestAnimationFrame(drawLive);
}

/** Convert pointer coordinates to the fixed 640×360 live-frame coordinates. */
function livePoint(event) {
  const rect = live.getBoundingClientRect();
  return {x:Math.max(0,Math.min(640,(event.clientX-rect.left)*640/rect.width)),
          y:Math.max(0,Math.min(360,(event.clientY-rect.top)*360/rect.height))};
}
live.onpointerdown = event => {
  if (!stream) return;
  dragStart = livePoint(event); selection = null;
  live.setPointerCapture(event.pointerId);
};
live.onpointermove = event => {
  if (!dragStart) return;
  const end = livePoint(event);
  selection = {x:Math.min(dragStart.x,end.x), y:Math.min(dragStart.y,end.y),
               width:Math.abs(end.x-dragStart.x), height:Math.abs(end.y-dragStart.y)};
  updateControls();
};
live.onpointerup = () => { dragStart = null; updateControls(); };
live.onpointercancel = () => { dragStart = null; selection = null; updateControls(); };

/** Enforce movement and selection rules in the UI; the server rechecks them. */
function updateControls() {
  byId("track").disabled = !snapshot || (snapshot.mode === "webcam" && (!stream || !selection || selection.width < 32 || selection.height < 32));
  byId("ack").disabled = !snapshot?.movement_enabled || !snapshot?.next_position;
  byId("occlude").disabled = snapshot?.mode !== "simulation" || snapshot?.state !== "TRACK";
}

/** Render a monotonically ordered snapshot; saved images remain untouched. */
function render(data) {
  if (snapshot && data.revision < snapshot.revision) return;
  snapshot = data;
  byId("state").textContent = data.state; byId("state").dataset.state = data.state;
  byId("mode").textContent = data.mode; byId("instruction").textContent = data.instruction;
  const point = p => p ? `(${p.x.toFixed(2)}, ${p.y.toFixed(2)}) m` : "—";
  byId("camera-position").textContent = point(data.camera);
  byId("viewpoint").textContent = point(data.plan?.selected?.position);
  byId("travel").textContent = data.plan?.selected ? `${data.plan.selected.cost.toFixed(2)} m` : "—";
  byId("next").textContent = data.next_position ? `${data.next_waypoint}: ${point(data.next_position)}` : "—";
  byId("evidence-source").textContent = data.evidence_source;
  byId("events").replaceChildren();
  for (const event of data.events) {
    const item = document.createElement("li"); item.textContent = `${event.seconds.toFixed(1)}s · ${event.message}`;
    byId("events").appendChild(item);
  }
  if (data.service_error) byId("error").textContent = "Service update failed: " + data.service_error;
  drawMap(); updateControls();
}

byId("start").onclick = () => command(startCamera);
byId("track").onclick = () => command(startTracking);
byId("stop").onclick = () => {
  stopCamera(); byId("error").textContent = "Camera stopped. The backend watchdog will treat silence as loss.";
};
byId("camera-choice").onchange = () => { if (stream) command(startCamera); };
byId("reset").onclick = () => command(async () => {
  stopCamera(); render(await request("/api/v1/reset", {}));
  byId("config").value = JSON.stringify(snapshot.scene, null, 2);
  placeholder(saved, "No webcam reference", "Use Track to begin the simulated map demo.");
  byId("saved-time").textContent = "No reference yet";
});
byId("occlude").onclick = () => command(async () => render(await request("/api/v1/occlude", {session:snapshot.epoch})));
byId("ack").onclick = () => command(async () => render(await request("/api/v1/waypoints/ack", {session:snapshot.epoch})));
byId("apply").onclick = () => command(async () => {
  generation++; tracker = null; selection = null; lastMatch = null;
  render(await request("/api/v1/reset", {mode:stream ? "webcam" : "simulation", scene:JSON.parse(byId("config").value)}));
  placeholder(saved, "Reference cleared", "Press Track after selecting a new region.");
  byId("saved-time").textContent = "No reference yet";
});
map.onclick = event => command(async () => {
  if (!snapshot) return;
  const rect = map.getBoundingClientRect();
  const x = (event.clientX-rect.left)*map.width/rect.width;
  const y = (event.clientY-rect.top)*map.height/rect.height;
  const scale = Math.min((map.width-60)/snapshot.scene.width, (map.height-60)/snapshot.scene.height);
  const left = (map.width-snapshot.scene.width*scale)/2;
  const bottom = (map.height-snapshot.scene.height*scale)/2;
  render(await request("/api/v1/pose", {session:snapshot.epoch, position:{
    x:(x-left)/scale,
    y:(map.height-bottom-y)/scale,
  }}));
});

/** Read-only polling never manufactures observations; revisions reject old replies. */
async function poll() {
  try {
    const data = await request("/api/v1/state");
    if (!snapshot) byId("config").value = JSON.stringify(data.scene, null, 2);
    render(data);
  } catch (error) { byId("error").textContent = "Service unavailable: " + error.message; }
  setTimeout(poll, 200);
}
placeholder(saved, "No reference saved", "A frame is saved when you press Track.");
placeholder(live, "Webcam is off", "Start webcam, draw a selection, then press Track.");
window.addEventListener("beforeunload", stopCamera);
drawLive(); poll();

/** Input: map world point. Output: canvas pixel coordinates; y is inverted. */
function toPixel(p) {
  const scale = Math.min((map.width - 60) / snapshot.scene.width, (map.height - 60) / snapshot.scene.height);
  return [
    (map.width - snapshot.scene.width * scale) / 2 + p.x * scale,
    map.height - (map.height - snapshot.scene.height * scale) / 2 - p.y * scale,
  ];
}

/** Input: position/color/label. Output: drawn world marker. */
function marker(ctx, p, color, label, r = 6) {
  const [x, y] = toPixel(p);
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
  ctx.fill();
  if (label) {
    ctx.font = "13px system-ui";
    ctx.fillText(label, x + 10, y - 10);
  }
}

/** Input: snapshot snapshot. Output: top-down map with safe route and candidates. */
function drawMap() {
  const ctx = map.getContext("2d");
  ctx.clearRect(0, 0, map.width, map.height);
  const s = snapshot.scene;
  ctx.strokeStyle = "#20354a";
  ctx.lineWidth = 1;
  for (let x = 0; x <= s.width; x += 0.5) {
    const a = toPixel({ x, y: 0 }),
      b = toPixel({ x, y: s.height });
    ctx.beginPath();
    ctx.moveTo(...a);
    ctx.lineTo(...b);
    ctx.stroke();
  }
  for (let y = 0; y <= s.height; y += 0.5) {
    const a = toPixel({ x: 0, y }),
      b = toPixel({ x: s.width, y });
    ctx.beginPath();
    ctx.moveTo(...a);
    ctx.lineTo(...b);
    ctx.stroke();
  }
  for (const r of s.obstacles) {
    const a = toPixel({ x: r.xmin, y: r.ymax }),
      b = toPixel({ x: r.xmax, y: r.ymin });
    const i = toPixel({ x: r.xmin - s.clearance, y: r.ymax + s.clearance }),
      j = toPixel({ x: r.xmax + s.clearance, y: r.ymin - s.clearance });
    ctx.fillStyle = "#ce886525";
    ctx.fillRect(i[0], i[1], j[0] - i[0], j[1] - i[1]);
    ctx.fillStyle = "#a57358";
    ctx.fillRect(a[0], a[1], b[0] - a[0], b[1] - a[1]);
  }
  const plan = snapshot.plan;
  if (plan) {
    for (const c of plan.candidates)
      marker(
        ctx,
        c.position,
        c.reason === "feasible" ? "#518d81" : "#644c54",
        "",
        3,
      );
    if (plan.selected) {
      ctx.strokeStyle = "#69b6ff";
      ctx.lineWidth = 3;
      ctx.beginPath();
      plan.selected.path.forEach((p, i) => {
        const xy = toPixel(p);
        if (i === 0) ctx.moveTo(...xy);
        else ctx.lineTo(...xy);
      });
      ctx.stroke();
      plan.selected.path.forEach((p, i) =>
        marker(ctx, p, "#69b6ff", String(i), 4),
      );
      marker(ctx, plan.selected.position, "#ffe29a", "Viewpoint", 8);
    }
  }
  marker(
    ctx,
    s.target,
    snapshot.state === "TRACK" ? "#7ddbc4" : "#ffe29a",
    snapshot.state === "TRACK" ? "Observed target" : "Remembered target",
  );
  marker(ctx, snapshot.camera, "#f3f7fc", "Camera");
  const a = toPixel(snapshot.camera),
    b = [a[0] + 32 * Math.cos(snapshot.yaw), a[1] - 32 * Math.sin(snapshot.yaw)];
  ctx.strokeStyle = "#f3f7fc";
  ctx.beginPath();
  ctx.moveTo(...a);
  ctx.lineTo(...b);
  ctx.stroke();
}
