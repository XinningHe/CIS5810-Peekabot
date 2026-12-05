/* REST/map adapter. Planning stays in Python. One operator per server. */
"use strict";
const element = (id) => document.getElementById(id);
const map = element("map");
let current = null,
  busy = false,
  revision = 0;

/** Input: route and optional JSON. Output: response object or HTTP error. */
async function request(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(
      typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail),
    );
    error.status = response.status;
    throw error;
  }
  return data;
}

/** Serialize UI writes. Polls started before a write cannot overwrite it. */
async function command(operation) {
  if (busy) return;
  busy = true;
  revision++;
  element("error").textContent = "";
  try {
    const data = await operation();
    render(data);
    return data;
  } catch (error) {
    element("error").textContent = error.message;
  } finally {
    busy = false;
  }
}

/** World metres -> pixels, with +y upward and a 30-pixel drawing margin. */
function toPixel(p) {
  return [
    30 + (p.x / current.scene.width) * (map.width - 60),
    map.height - 30 - (p.y / current.scene.height) * (map.height - 60),
  ];
}

/** Draw one labeled world marker; no return value. */
function marker(ctx, p, color, label = "", radius = 6) {
  const [x, y] = toPixel(p);
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.arc(x, y, radius, 0, Math.PI * 2);
  ctx.fill();
  if (label) {
    ctx.font = "13px system-ui";
    ctx.fillText(label, x + 10, y - 10);
  }
}

/** Current snapshot -> map, candidate evaluations, route and desired yaw. */
function drawMap() {
  const ctx = map.getContext("2d"),
    scene = current.scene;
  ctx.clearRect(0, 0, map.width, map.height);
  ctx.strokeStyle = "#20354a";
  ctx.lineWidth = 1;
  for (let x = 0; x <= scene.width; x += 0.5) {
    ctx.beginPath();
    ctx.moveTo(...toPixel({ x, y: 0 }));
    ctx.lineTo(...toPixel({ x, y: scene.height }));
    ctx.stroke();
  }
  for (let y = 0; y <= scene.height; y += 0.5) {
    ctx.beginPath();
    ctx.moveTo(...toPixel({ x: 0, y }));
    ctx.lineTo(...toPixel({ x: scene.width, y }));
    ctx.stroke();
  }
  for (const r of scene.obstacles) {
    const a = toPixel({ x: r.xmin, y: r.ymax }),
      b = toPixel({ x: r.xmax, y: r.ymin });
    const i = toPixel({
      x: r.xmin - scene.clearance,
      y: r.ymax + scene.clearance,
    });
    const j = toPixel({
      x: r.xmax + scene.clearance,
      y: r.ymin - scene.clearance,
    });
    ctx.fillStyle = "#ce886525";
    ctx.fillRect(i[0], i[1], j[0] - i[0], j[1] - i[1]);
    ctx.fillStyle = "#a57358";
    ctx.fillRect(a[0], a[1], b[0] - a[0], b[1] - a[1]);
  }
  if (current.plan) {
    for (const c of current.plan.candidates)
      marker(
        ctx,
        c.position,
        c.reason === "feasible" ? "#518d81" : "#644c54",
        "",
        3,
      );
    if (current.plan.selected) {
      const chosen = current.plan.selected;
      ctx.strokeStyle = "#69b6ff";
      ctx.lineWidth = 3;
      ctx.beginPath();
      chosen.path.forEach((p, i) => {
        if (i === 0) ctx.moveTo(...toPixel(p));
        else ctx.lineTo(...toPixel(p));
      });
      ctx.stroke();
      chosen.path.forEach((p, i) => marker(ctx, p, "#69b6ff", String(i), 4));
      marker(ctx, chosen.position, "#ffe29a", "Viewpoint", 8);
    }
  }
  marker(
    ctx,
    scene.target,
    !current.pipeline && current.state === "TRACK" ? "#7ddbc4" : "#ffe29a",
    "Supplied world target",
  );
  marker(ctx, current.camera, "#f3f7fc", "Camera");
  const [x, y] = toPixel(current.camera);
  ctx.strokeStyle = "#f3f7fc";
  ctx.beginPath();
  ctx.moveTo(x, y);
  ctx.lineTo(x + 32 * Math.cos(current.yaw), y - 32 * Math.sin(current.yaw));
  ctx.stroke();
}

/** REST snapshot -> controls and drawing. Does not create evidence. */
function render(data) {
  current = data;
  element("state").textContent = data.state;
  element("instruction").textContent = data.instruction;
  element("facts").textContent =
    `Mode: ${data.pipeline ? "live pipeline" : data.mode} · target: ${data.target_id ? (data.pipeline ? "selected person (world position supplied)" : data.target_id) : "not selected"} · camera: (${data.camera.x.toFixed(2)}, ${data.camera.y.toFixed(2)}) m`;
  element("evidence").textContent =
    `Evidence: ${data.last_evidence} · route version: ${data.plan_id}`;
  element("ack").disabled = !data.ack_allowed;
  element("occlude").disabled =
    data.mode !== "simulation" || data.state !== "TRACK";
  element("select").disabled = !!data.pipeline || !["IDLE", "LOST"].includes(data.state);
  element("reset").disabled = !!data.pipeline && ["starting", "running", "stopping"].includes(data.pipeline.status);
  element("apply").disabled = element("reset").disabled;
  drawMap();
  if (typeof renderPipeline === "function") renderPipeline(data);
}

element("select").onclick = () =>
  command(() =>
    request("/api/v1/select", {
      epoch: current.epoch,
      target_id: "demo-target",
    }),
  );
element("occlude").onclick = () =>
  command(() =>
    request("/api/v1/pose", {
      epoch: current.epoch,
      position: { x: 2, y: 0.5 },
    }),
  );
element("ack").onclick = () =>
  command(async () => {
    const snapshot = current;
    try {
      return await request("/api/v1/waypoints/ack", {
        epoch: snapshot.epoch,
        plan_id: snapshot.plan_id,
        waypoint_index: snapshot.next_waypoint,
      });
    } catch (error) {
      if (error.status !== 409) throw error;
      const latest = await request("/api/v1/state");
      if (latest.ack_allowed && latest.epoch === snapshot.epoch &&
          latest.plan_id === snapshot.plan_id && latest.next_waypoint === snapshot.next_waypoint) {
        throw error;
      }
      return latest;
    }
  });
element("reset").onclick = () =>
  command(async () => {
    const data = await request("/api/v1/reset", { mode: "simulation" });
    element("config").value = JSON.stringify(
      { mode: data.mode, ...data.scene },
      null,
      2,
    );
    return data;
  });
element("apply").onclick = () =>
  command(() => request("/api/v1/reset", JSON.parse(element("config").value)));
map.onclick = (event) =>
  command(() => {
    const r = map.getBoundingClientRect();
    const px = ((event.clientX - r.left) * map.width) / r.width,
      py = ((event.clientY - r.top) * map.height) / r.height;
    return request("/api/v1/pose", {
      epoch: current.epoch,
      position: {
        x: ((px - 30) / (map.width - 60)) * current.scene.width,
        y: ((map.height - 30 - py) / (map.height - 60)) * current.scene.height,
      },
    });
  });

/** Serialize read polls and discard reads that raced a local command. */
async function poll() {
  const started = revision;
  try {
    const data = await request("/api/v1/state");
    if (!busy && started === revision) {
      if (!current)
        element("config").value = JSON.stringify(
          { mode: data.mode, ...data.scene },
          null,
          2,
        );
      render(data);
    }
  } catch (error) {
    element("error").textContent = "Service unavailable: " + error.message;
  }
  setTimeout(poll, 200);
}
poll();
