# Peekabot

CIS 5810 team project: identity-aware person tracking, motion prediction and
active viewpoint selection during occlusion. The live demo uses one Studio
workspace and an imported, estimated 3D scene. Atlas is the spatial backend.

**Demo branch:** `demo`. The [Atlas demo branch](https://github.com/ViruVilvanathan/Robotics/tree/demo) is pinned as a Git submodule at `vendor/robotics`. Peekabot records the exact Atlas commit; setup and launch synchronize it automatically. Do not independently switch the submodule to a floating branch.

## Quick start — macOS and Linux

Install native Python 3.11 and Git (no Rosetta on Apple Silicon). On Linux, install your distribution's Python 3.11 venv support, Git, curl, and OpenCV runtime libraries (e.g. libgl1 and libglib2.0-0 on Ubuntu). Clone only Peekabot:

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
Keep Device set to Auto. The existing inference code selects an available MPS, CUDA or CPU backend.

| Platform | Setup profile | Runtime device |
| --- | --- | --- |
| Apple Silicon | Existing torch 2.15.0 / torchvision 0.29.2 | MPS or CPU |
| Intel Mac | torch 2.2.2 / torchvision 0.17.2 (legacy official x86 wheels) | CPU |
| Linux x86-64 | torch 2.8.0 / torchvision 0.23.0, CUDA 12.8 wheels when NVIDIA driver advertises 12.8+; otherwise CPU wheels | CUDA or CPU |

Intel and Linux profiles require first-run hardware validation; CPU inference may be slower. Windows users can try Linux under WSL2, but the live camera must be exposed to Linux as a working /dev/video device; native Windows and WSL webcam passthrough are not supported by this installer. Linux ARM64 is not yet configured.

To force CPU wheels on Linux, run `PEEKABOT_TORCH=cpu bash scripts/workstation.sh setup`. To require a compatible NVIDIA driver, use `PEEKABOT_TORCH=cuda`. Setup checks imports, NumPy interoperability and CPU NMS. Runtime Auto still checks actual accelerator availability. Existing working environments do not need setup again.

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

## Labeled experiments and rate sweeps

Start the camera once, enroll once, then choose a scenario and click Start segment before each attempt and End segment after it. The same recording retains repeated segments, approximate video seek points, latest published host capture timestamps, and frame IDs. Stop camera, download trial ZIP; each recording has a segments JSON index. Incomplete segments are explicitly marked. The composite is asynchronous, and labels are operator annotations, not accuracy ground truth.

To extract individual scenario folders with matching inference, UI and belief logs (and optional MP4 clips, with ffmpeg installed):

```sh
python3.11 scripts/extract_trial_segments.py ~/Downloads/peekabot-trial.zip --output trial-segments --clips
```

Omit `--clips` for log-only extraction, or add `--label active_recovery` to select a scenario. Use a new output directory. Incomplete segments are skipped; video offsets and capture boundaries are approximate.

Settings exposes camera FPS requests (native, 15, 24, 30, 60) and replay FPS (8, 15, 24, 30; default 15). Change between camera runs. Drivers can ignore requests. Inference already consumes the newest camera frame without a fixed rate cap; the analyzed-image UI still publishes at 5 Hz. Live throughput shows measured capture/inference FPS, skipped source frames and p95 capture-to-evidence latency over a short rolling window; the same metrics are logged once per second. Replay FPS is independent of inference and does not create extra measurements. The 64 MiB per-replay and 128 MiB total replay limits still apply. For rate comparisons keep scene, target, model, camera resolution and pose fixed and label steady-state intervals.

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
available for experiments; the optional offline model setup is currently Apple Silicon only. Install their models only with
`bash scripts/workstation.sh setup --with-offline-models`. They are not required
for the current imported-scene demo. Generated API reference files can be
recreated with `python scripts/build_recovery_reference.py`.

The original course specifications and evaluation evidence are retained.
The retired patch-matching prototype and old frontend remain in
[the pre-cleanup snapshot](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7). No real-world recovery accuracy,
calibrated uncertainty or safe navigation is certified by software tests.
