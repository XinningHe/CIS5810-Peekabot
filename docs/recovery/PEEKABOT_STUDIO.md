# Peekabot spatial perception workspace

Open http://localhost:8000/peekabot after launching the existing workstation.
The old /active-perception and / routes remain unchanged.

Reconstruct: choose video or scan webcam; confirm static room, then reconstruct.
Capture keyframes and inference budget are independent (6-view default).
The source pane shows local video, capture frames or selected RGB evidence.
The native WebGL viewport supports GPU depth testing, orbit, shift-drag pan,
zoom, fit, model-Z view, point density and camera frustums. Model Z is not
assumed to be gravity. Point data and coordinate frames are not modified.
A saved scene restores processed RGB views; original video playback is
browser-session-local. Use Refresh preview for older saved artifacts.
One page contains capture, reconstruction and live camera controls. Start the camera
without switching tabs; the reconstructed world remains mounted. Live video uses
native captured pixel dimensions, a latest-frame camera buffer and an independent
JPEG encoder/stream. The actual frame rate depends on the camera, encoding and
browser; no fixed FPS or sensor-native mode is guaranteed. Inspect the separate
analyzed-frame detail for exact-token detections. No boxes are copied onto newer
raw frames. Stopping clears the raw stream. Keyframe selection highlights the
camera pose without replacing a live feed. Enrollment, metric localization,
motion and recovery integration remain pending in the new frontend.

Module boundaries: core.js owns API, shared state and gates; scene.js owns
display-only GPU geometry; evidence.js owns media; workspaces.js contains
registry plugins (id, label, render(ctx) returning actions, steps and notes);
main.js composes the shell, timeline, settings and controls; studio.css defines
the responsive visual system. Register a future module in main.js. Modules contribute to the same page; no workspace tabs. Publish
validated line overlays using scene.setLayer(id,{positions,colors,visible})
with matching Float32Array triples, pairs of vertices per segment. Overlay
layers clear when the artifact changes. Plugins must republish only current
world-frame evidence; do not equate model units with verified metres.

No reconstruction or tracking algorithm changes. Independent preview is opt-in;
legacy camera and recorded-video processing remain on the original acquisition path.
The scan-job diagnostic preview remains separate and bounded. No CDN, build system or new
runtime package. If WebGL fails, use the legacy workspace.
Run node validation/studio-unit.mjs and, with Playwright installed and local
server running, node validation/studio-browser.cjs (mock APIs, not hardware).
Run existing Python regression suites separately; validate actual phone-video
geometry and MPS execution on the Mac. Browser tests are not hardware tests.

## Imported demo scene (estimated geometry)

In Reconstruct, use **Import scene** and choose the prepared Peekabot scene ZIP (64 MiB maximum). This creates a new saved scene without MapAnything, PnP or a live camera. The importer reads only the two versioned NPZ artifacts, validates array headers, finite geometry, proper rotations, matching provenance and estimated occupancy, assigns a fresh map ID and generates a 36k-point preview. Existing scenes remain unchanged. Load the saved imported demo scene using the normal dropdown. Imported scenes cannot use surveyed reconstruction/track stages. The capture poses are not webcam poses; the map is estimated and is not physically safety validated. Operator-confirmed pose, Atlas state-machine adapter and live recovery remain pending; do not treat a preview as a successful tracking demo.
