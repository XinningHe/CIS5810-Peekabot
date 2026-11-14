# Peekabot recovery UI add-on

> Legacy standard-library demo. The current native identity/motion runtime is
> described in [README.md](README.md); its validation does not imply this
> browser demo's camera permissions, rendering, or Docker runtime were verified.

Adds a top-down recovery map, a frozen selected reference frame, a current host
webcam feed, and a Track button to the existing CIS5810-Peekabot checkout.
The detector and state-machine files are not included or overwritten by this
add-on. It imports the tested `peekabot.state_machine` already in your repo.
The recovery package's `__init__.py` is supplied along with its implementations.
Nothing has been pushed to GitHub.

## Install into your checkout

Download the ZIP, then run from your existing repository root:

```bash
unzip -o ~/Downloads/Peekabot_Recovery_UI_Addon.zip -d .
python scripts/validate_recovery.py
docker compose -f compose.recovery.yaml up --build
```

Open http://localhost:8000 in your Mac's browser. REST reference: /docs.
Docker captures no camera device. The host browser captures the webcam and
performs patch matching; it sends Boolean match evidence to the container.
There are no new Python dependencies, NVIDIA requirements or model downloads.
The Docker build runs Python tests before creating the runtime image.

For a quick run without Docker:

```bash
python -m peekabot.demo.server --host 127.0.0.1 --port 8000
```

Run this from the repo root with Python 3.10+; no pip install is needed for
this add-on. Existing detector dependencies are separate.

## First map demo (no camera required)

1. Press **Track** while the mode is simulation. It reaches VERIFY then TRACK.
2. Press **Occlude simulated target**. The single known obstacle moves into
   the camera-target sightline; the camera remains fixed.
3. After the brief COAST period, candidate viewpoints and a blue route appear.
4. Press **Acknowledge waypoint arrival** for each simulated movement segment.
5. When visibility is restored, VERIFY pauses movement; three positive
   observations restore TRACK. Recovery may happen before the last waypoint.

The saved/live frame sections are clearly empty in simulation; no real images
are claimed. The reference and webcam panels become active in webcam mode.

## Webcam demonstration

1. Open **Scene configuration** and enter measured camera, target and obstacle
   coordinates in metres. Apply the scene. These coordinates are assumptions,
   not estimates from image pixels. The workspace is assumed completely known.
2. Press **Start webcam** and allow camera access. Use the camera dropdown to
   select the external webcam; changing it restarts capture and clears tracking.
3. Drag a box around a distinctive object or textured shirt region. The box
   must be at least 32×32 pixels in the displayed 640×360 capture coordinates.
   Prefer a region with a pattern and boundaries rather than a plain shirt.
4. Press **Track**. The left image freezes as the reference; the right image
   stays live with the appearance-match box. The supervisor requires three
   consecutive unique matches before TRACK.
5. Physically occlude the selected region. Repeated weak or ambiguous matches
   lead to COAST and a recovery route. The supplied obstacle/map must describe
   the physical scene for this route to be meaningful.
6. Move the webcam along the route; acknowledge each arrival after physically
   reaching it. Face the remembered target. The UI position is supplied by
   those clicks, not localized from webcam motion.
7. Reappearance that matches the saved patch enters VERIFY then TRACK.

The simulated occlusion button is disabled in webcam mode. Changing scene
geometry clears the reference and requires a fresh Track selection. To show
actual recovery with an already occluding box, set its stationary footprint and
the remembered target location consistently with your controlled scene. This
version does not estimate the last visible target's changing world position.

## What is implemented

| Location | Responsibility |
| --- | --- |
| `peekabot/recovery/contracts.py` | Immutable metre-based positions, obstacles and bounded scene |
| `peekabot/recovery/geometry.py` | Sightlines, footprint inflation and complete-segment checks |
| `peekabot/recovery/planning.py` | Deterministic four-neighbour A* and collinear waypoint compression |
| `peekabot/recovery/viewpoints.py` | Sample target-facing viewpoints; choose shortest feasible planned route |
| `peekabot/demo/session.py` | Connect evidence, the existing state machine, recovery and guidance |
| `peekabot/demo/server.py` | Local JSON REST adapter and independent observation/watchdog worker |
| `peekabot/demo/static/tracker.js` | Fixed-reference visual patch matcher with ambiguity rejection |
| `peekabot/demo/static/ui.js` | Camera lifecycle, ROI selection, frozen reference, map and REST commands |
| `Dockerfile.recovery`, `compose.recovery.yaml` | Isolated recovery service on localhost:8000 |

## Validation

```bash
python scripts/validate_recovery.py
node scripts/test_tracker.cjs
node --check peekabot/demo/static/ui.js
python scripts/run_recovery_ui_tests.py
# With a service already running; resets the current demo session:
python scripts/smoke_recovery.py --url http://localhost:8000
```

Python checks stop at the first failing module. JavaScript validation requires
Node only for development, not for running the UI or the Docker image.

Validated here: 57 Python behavioral tests, 14 JavaScript tracker assertions,
JavaScript syntax, and UI logic with a mocked DOM/camera connected to live REST.
The latter covers selection, saved reference preservation, matching, loss,
planning, verification and recovery. It is not a real browser rendering test.
Docker is unavailable here. The browser download returned a truncated archive,
so visual rendering, browser permissions and physical webcam behavior remain
unverified. Docker build/startup also remain to be checked on your Mac.

## Practical limits

The appearance matcher is normalized RGB patch correlation, not YOLO or a
learned identity verifier. It searches a 160×90 frame at 0.85/1/1.15 reference
scales, approves scores ≥0.90 with a ≥0.04 margin over a separate competing
region, and keeps its reference immutable. Repeated/textureless patterns,
viewpoint rotations, large scale changes and deformation can break it. These
thresholds are baseline settings, not calibrated identity probabilities.

The target is stationary in world coordinates. Map geometry, observer clearance
and target-facing orientation are supplied. Unseen space is not reconstructed.
The route is shortest among sampled viewpoints under the grid planner; it is
not a globally optimal continuous human path. No path/budget failure enters
LOST. A recovery deadline of 60 seconds supports a human-paced demo.

See `docs/RECOVERY_DEMO_INTERFACES.md` for APIs and implementation decisions,
and `docs/RECOVERY_DEMO_DEBUGGING.md` for the integration/debugging record.
