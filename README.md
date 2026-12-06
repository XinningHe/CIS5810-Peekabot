# Peekabot

CIS 5810 team project: identity-aware person tracking, motion prediction and
active viewpoint selection during occlusion. The live demo uses one Studio
workspace and an imported, estimated 3D scene. Atlas is the spatial backend.

**Demo branch:** `demo`. The [Atlas demo branch](https://github.com/ViruVilvanathan/Robotics/tree/demo) is pinned as a Git submodule at `vendor/robotics`. Peekabot records the exact Atlas commit; setup and launch synchronize it automatically. Do not independently switch the submodule to a floating branch.

## Quick start — Apple Silicon

Install native arm64 Python 3.11 and Git. Clone only Peekabot:

```sh
git clone --branch demo --recurse-submodules https://github.com/XinningHe/CIS5810-Peekabot.git
cd CIS5810-Peekabot
bash scripts/workstation.sh setup
bash scripts/workstation.sh launch
```

Open **http://localhost:8000/peekabot**. Both older UI URLs redirect here.
Setup installs the native perception runtime and Atlas geometry environment,
with verified YOLO and OSNet model weights. It does not download MapAnything
or Depth Anything for the live demo. Grant macOS camera access to the launching terminal.
Use device Auto/MPS on Apple Silicon; CPU is available for debugging.

## Update an existing installation

```sh
git fetch origin
git switch demo
git pull --ff-only
bash scripts/workstation.sh launch
```

Launch initializes/updates the pinned Atlas submodule and rebinds the existing Atlas Python environment to it. No routine model or dependency reinstall is required. Your separate Robotics checkout is untouched. If dependencies are missing, run setup once. Git users can also run `git pull --recurse-submodules` to update the submodule immediately.

## Run the demo

1. Import a prepared scene ZIP (maximum 64 MiB) containing
   `scene_external.npz` and `voxels_demo.npz`. Raw GLB/video is not a supported
   direct import. Prepare the scene offline; see the [scene contract](docs/recovery/PEEKABOT_STUDIO.md).
2. Wait for the exact Atlas planning grid. Start the camera.
3. Place the camera on a traversable cell; set heading, height, tilt and
   horizontal FOV. Confirm the assumed stationary pose.
4. Enter the known standing height and enable the required feet-visible proxy only with a reliable full-body view. Atlas checks the projected head against the detected box; no additional pose model is used. Enroll
   one person using the analyzed frame or self-enrollment countdown.
   Spatial tracking arms when all prerequisites are ready.
5. Occlude the target. Observe the estimated ground-plane belief, uncertainty
   region, mapped blocker hypothesis and any useful recovery viewpoint.
6. Declare camera moving before repositioning. Review the historical candidate,
   follow the green accepted route if appropriate, and confirm the actual new pose. Identity and recording remain active while spatial tracking is suspended. The estimated workflow starts a fresh
   spatial belief; it does not claim independently measured localization or
   continuous cross-pose recovery.
7. Record data or screen + data and download backend episode/belief logs for
   independent evaluation.

## Architecture

```mermaid
flowchart LR
    F[Camera] --> D[YOLO + ByteTrack]
    D --> I[OSNet identity gate]
    I --> E[Fresh footpoint evidence]
    E --> B[Atlas world belief]
    G[Imported voxel map] --> B
    G --> P[Atlas clearance and visibility planner]
    B --> P
    P --> U[Studio advisory recovery]
    F --> U
```

| Component | Responsibility |
| --- | --- |
| [Perception pipeline](peekabot/web/pipeline.py) | Native camera, model inference, identity enrollment and frame provenance |
| [Identity verifier](peekabot/identity/verifier.py) | Appearance verification and ambiguity handling |
| [Evidence contract](peekabot/recovery/atlas_evidence.py) | Identity-approved, current-frame footpoint observations |
| [Scene importer](peekabot/web/external_scene.py) | Bounded, validated data-only ZIP import |
| [Demo pose](peekabot/web/demo_pose.py) | Operator-assumed pose and approximate intrinsics |
| [Atlas worker](peekabot/web/atlas_worker.py) | World belief, planning grid and viewpoint candidates |
| [Studio](peekabot/web/static/studio/) | Sole browser UI, source cloud, planning map, recording and advisory paths |

Atlas uses a 1.5 s short trajectory and a 30 s bounded estimated-demo search. Global and rotational candidates remain available; up to 12 additional routes sample mapped occluder flanks. The same visibility-gain and travel-cost score ranks all candidates.
Unknown voxels are not free; the visibility utility is not calibrated
information gain. Scene scale, pose, ground-contact proxy and uncertainty are
estimates. Routes are advisory, not autonomous robot control.

## Tests and evidence

```sh
.venv-runtime/bin/python -m pytest -ra
.active-perception/atlas-venv/bin/python -m pytest vendor/robotics/Atlas/tests -ra
npm ci
npx playwright install chromium
npm run test:unit
.venv-runtime/bin/python scripts/run_integration_checks.py --browser
```

For the paired contract test install Atlas into a dedicated common test
environment; confirm `import atlas.perception.evidence_runtime` succeeds,
then run `python -m pytest -ra tests/integration/test_atlas_contract.py`.
The browser smoke mocks API responses, not hardware or real scene accuracy.
See [commissioning gates](docs/recovery/DEMO_COMMISSIONING.md) and the
[metrics toolkit](peekabot_metrics_toolkit/README.md). Stop the Studio camera
before using the standalone native metrics recorder.

## Documentation and optional research tools

- [Studio guide and scene format](docs/recovery/PEEKABOT_STUDIO.md)
- [Commissioning and validation plan](docs/recovery/DEMO_COMMISSIONING.md)
- [Native runtime checks and model provenance](docs/recovery/NATIVE_RUNTIME_VALIDATION.md)
- [API docs](docs/recovery/API.md) — live schema at `/docs` and `/openapi.json`
- [Historical research guides](docs/recovery/HISTORY.md)

Optional surveyed reconstruction, depth evaluation and native replay remain
available for experiments; install their models only with
`bash scripts/workstation.sh setup --with-offline-models`. They are not required
for the current imported-scene demo. Generated API reference files can be
recreated with `python scripts/build_recovery_reference.py`.

The original course specifications and evaluation evidence are retained.
The retired patch-matching prototype and old frontend remain in
[the pre-cleanup snapshot](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7). No real-world recovery accuracy,
calibrated uncertainty or safe navigation is certified by software tests.
