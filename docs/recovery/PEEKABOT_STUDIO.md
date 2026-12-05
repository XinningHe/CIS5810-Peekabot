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
Observe starts/stops the existing live inference pipeline and shows image-space
detections associated with the same frame token. Enrollment, metric localization,
motion and recovery integration are not implemented in the new workspace.
Recover is an explicit pending workspace, not a synthetic demo.

Module boundaries: core.js owns API, shared state and gates; scene.js owns
display-only GPU geometry; evidence.js owns media; workspaces.js contains
registry plugins (id, label, description, render(ctx), optional leave(ctx));
main.js composes the shell, timeline, settings and controls; studio.css defines
the responsive visual system. Register a future module in main.js. Publish
validated line overlays using scene.setLayer(id,{positions,colors,visible})
with matching Float32Array triples, pairs of vertices per segment. Overlay
layers clear when the artifact changes. Plugins must republish only current
world-frame evidence; do not equate model units with verified metres.

No reconstruction or tracking backend changes. No CDN, build system or new
runtime package. If WebGL fails, use the legacy workspace.
Run node validation/studio-unit.mjs and, with Playwright installed and local
server running, node validation/studio-browser.cjs (mock APIs, not hardware).
Run existing Python regression suites separately; validate actual phone-video
geometry and MPS execution on the Mac. Browser tests are not hardware tests.
