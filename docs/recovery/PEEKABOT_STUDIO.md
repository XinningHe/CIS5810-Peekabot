# Peekabot

Open http://localhost:8000/peekabot. One continuous workspace: live physical camera
on the left, imported world geometry on the right. No scanning or reconstruction
controls on this route. Legacy workflows remain at /active-perception.

## External scene contract

Import a prepared Peekabot scene ZIP (e.g. peekabot_demo_scene.zip). The frontend
adapter expects POST /api/v1/atlas/import-scene with the original ZIP as the
request body (Content-Type: application/zip), with the current run ID in the
query string (empty if no session). Maximum 64 MiB. The server checks the active
scene before and after staging; validates versioned NPZ artifacts, geometry,
proper rotations and estimated occupancy; then atomically creates a new saved
scene. The UI uses the existing status and cloud endpoints and the completed
import_scene stage. Legacy completed reconstruction previews also work.
Imported scene geometry is estimated, read-only in the surveyed workflow,
and does not establish a measured webcam pose or physical safety.

The viewport renders the server's RGB point-cloud preview, not a GLB mesh.
It preserves actual geometry coordinates. A scale is labeled validated only
when the backend returns metric=true. Z view is model Z, not an inferred floor.
The live webcam uses the native-resolution independent JPEG stream; analyzed
frames are available in a separate collapsed inspector. Stop before importing
or opening another scene. No target or planned path is fabricated.

## Extension points

core.js: API, state store, revision gating. scene.js: GPU display and overlay
layers; evidence.js: independent live camera and exact analyzed frame.
workspaces.js: composable feature modules (id, label, render(ctx)), returning
actions/notes, registered in main.js. Localization, belief and planner modules
can contribute controls and scene.setLayer(...) without navigation or replacing
the viewports. Keep estimated/assumed poses distinct from measured evidence.
No backend reconstruction or tracking changes in this UI commit.

Run node validation/studio-unit.mjs and node validation/studio-browser.cjs
(with Playwright and server running). The browser test mocks the implemented
import contract; physical camera and actual package import need integration tests.

## Stabilization integration staging

The Select target control opens the exact analyzed frame. Click an observed
person box there; the original run, epoch, frame token and track ID are sent to
the existing enrollment API. Raw live video is never used for selection.
The server retains authority over frame expiry and enrollment validity.

The recovery display consumes only the live, current-pose, matching-map metric
belief returned by the server. Observed trail, short forecast, search uncertainty
and simulated/candidate paths use separate layers; no short forecast is drawn
in search-only mode. Estimated imported geometry remains unlocalized and does
not unlock the surveyed backend. This is not the operator-confirmed pose
implementation and does not execute a recovery candidate.

Both stabilization tips are merged in integration/active-perception-stabilized;
the canonical branch remains unchanged pending full paired regression and
the external-scene pose/tracking contract.
