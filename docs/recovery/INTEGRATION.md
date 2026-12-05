# Run and merge recovery

> **Scope: Original supplied-map service guide.** For current operation, use the [main README](../../README.md).

> This guide describes the original map-service delivery and its legacy
> operator-approval REST client. For the newer OSNet identity/motion runtime,
> use [IDENTITY_MOTION_STARTUP.md](IDENTITY_MOTION_STARTUP.md). Current validation
> and remaining physical/browser/Docker limits are in [VALIDATION.md](VALIDATION.md).

Prepared against upstream main commit `20ec7d6bf570702ad008ca596e84f660f55d2c00`. No remote changes were made. This package adds missing recovery implementations and a map service; it retains the existing detector/tracker and improves the current supervisor through a public replanning interface.

## Install and validate

From repository root, with Python 3.10+ (tested on Python 3.12):

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[web,test]'
python -m pytest
python scripts/run_integration_checks.py
# Optional Node 20+ test, no npm installation needed:
python scripts/run_integration_checks.py --ui
```

For the exact tested web/test dependency closure on Python 3.12:

```sh
python -m pip install -r requirements/recovery.lock
python -m pip install --no-deps -e .
```

The lock is the CPU web/test environment, not a YOLO model environment. To add the current detector's optional dependencies, use the existing yolo/video extras separately.

## Start the map

```sh
python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000. Click Select target, wait for TRACK, click Move to occluded view, then acknowledge waypoints until the oracle confirms recovery. Reset simulation restarts at IDLE. This uses supplied geometry and a simulated sightline, not live computer vision.

Docker alternative, after installing Docker Desktop:

```sh
docker compose -f compose.recovery.integration.yaml up --build
docker compose -f compose.recovery.integration.yaml exec recovery python scripts/smoke_recovery_map.py
docker compose -f compose.recovery.integration.yaml logs -f recovery
docker compose -f compose.recovery.integration.yaml down
```

Open the same host browser URL. Inside the container, use http://127.0.0.1:8000/api/v1/state. One worker owns one in-memory session. The image build runs Python tests before copying its validation marker into the runtime stage. It does not execute Node UI checks during build. No GPU/model download is needed for the map service. Container execution was unavailable in authoring QA.

## Connect existing tracking

For an in-process controller, use TrackerRecoveryBridge:

```python
from peekabot.recovery import RecoveryController
from peekabot.recovery.tracker_bridge import TrackerRecoveryBridge

controller = RecoveryController(mode="external", scene=measured_scene)
bridge = TrackerRecoveryBridge(controller)

# When the operator clicks a currently observed track:
bridge.select(selected_track)

# On each detector/tracker result:
snapshot = bridge.update(result, tracks, identity_approved=verifier_decision)

# Keep calling between frames to enforce silence/deadlines:
snapshot = controller.tick()
```

verifier_decision must come from a real verifier or operator. A high detector score or unchanged track ID alone is not independent identity verification. The adapter is contract-tested using FakeDetector output and selected-track dictionaries; actual ByteTrack inference was not run in authoring QA.

For the REST map and a native Mac camera:

```sh
python -m pip install -e '.[yolo,video,web,test]'
python examples/run_recovery_tracking_webcam.py --camera 0 --url http://localhost:8000
```

The service must already be running. The client resets it to external mode using configs/recovery_demo.json; provide your own measured --scene file. Click the person in the OpenCV window. Press v to approve their identity for a short confirmation burst; after TRACK, continued same-ID association is only a demo proxy. After loss, press v again when the selected person returns. Physically move along the map route, then use space or the map button to acknowledge each arrival. q quits and releases the webcam. Do not click a returning new ID and interpret that as same-episode recovery: new selection starts a new episode.

The native client is an unverified hardware/model example, not a measured person-recovery result. Adjust the original detector's 0.20 s stale threshold only after timing actual inference; slow inference may yield STALE and prevent tracking. Do not bypass stale/identity checks just to get a demonstration to advance.

## Browser check

```sh
npm ci
npx playwright install chromium
python scripts/run_integration_checks.py --browser
```

The real-browser check was not run here because Chromium download failed. The Node VM check validates commands and rendering calls against a real service, not actual pixels or permissions.

## Applying the delivered patch

The outer delivery ZIP contains recovery-integration.patch, files/ with changed source, and HOW_TO_APPLY.md. Prefer the patch; it preserves context and fails when your local work conflicts instead of overwriting it. Commit or deliberately stash your own changes first. Review the patch and tests before committing. Use a feature branch and a pull request; no automated push is included.
