# Atlas integration baseline and native device commissioning

Integration branch combines the identity binding gate with static depth and floor UI changes without modifying existing main or feature branches. The first CI installation failed before tests, at pip check: torchreid requires chardet, flake8, future, imageio, isort, six, tb-nightly and yapf. The baseline workflow now explicitly installs these dependencies. Fresh CI results must be checked before modifying inference.

## Native Mac

Use the existing identity motion startup and depth documentation for model setup and checksums. Confirm arm64 interpreter, torch/torchvision versions, camera permissions, and `pip check`. Do not copy an x86 environment. The documented Torchreid no-deps installation needs the eight additional dependencies above.

```sh
git fetch origin
git switch --track origin/feature/atlas-active-3d-perception
python3.11 -m venv .venv-runtime
source .venv-runtime/bin/activate
python -m pip install wheel
python -m pip install 'numpy==1.26.4' 'torch==2.2.2' 'torchvision==0.17.2' 'opencv-python>=4.11,<4.12' -e '.[video,web,test,depth,identity,yolo]'
python -m pip install --no-deps --no-build-isolation 'git+https://github.com/KaiyangZhou/deep-person-reid.git@f8cd150fdf77e8d9e1ed143b7f308c2c609ded50'
python -m pip install chardet flake8 future imageio isort six tb-nightly yapf
python -m pip check
python -m pytest -ra
node scripts/test_pipeline_ui.cjs
node scripts/test_depth_ui.cjs
python -c 'import platform,torch,torchvision;print(platform.machine(),torch.__version__,torchvision.__version__,torch.backends.mps.is_available())'
```

Existing setup files: docs/recovery/IDENTITY_MOTION_STARTUP.md and docs/recovery/DEPTH.md. Keep checkpoints and recordings private and outside Git history. Freeze the resolved environment once validated.

Detector and identity support auto/cpu/mps/cuda at backend level. On Mac, auto resolves to MPS if available. Browser default remains CPU, and the browser exposes auto/cpu/mps for detection/identity; the separate metric depth selector supports CPU/MPS/CUDA explicitly. ByteTrack performs CPU numerical processing; detector output and OSNet embeddings are explicitly copied to CPU. The depth backend uses FP32 and does not auto-select. Device selection is not proof of acceleration; earlier documented torchvision NMS failures may recur. Run the smoke/benchmark below with `PYTORCH_ENABLE_MPS_FALLBACK=0`; unsupported operators must fail loudly. Explicitly select CPU when necessary and preserve the error log. No automatic fallback policy is claimed.

The browser service is the sole webcam owner. Atlas can read the existing loopback state and token-matched JPEG endpoint, with current frame, target UID, detector status, candidate/bound ID and observed detection checks. Do not use the old supplied planner camera/target coordinate fields as measured pose or target position. Atlas's consumer is experimental and currently requires stationary camera mode and operator-approved feet visibility. No physical recovery accuracy or real Mac benchmark has been established.

## Model probe

Use a local real image and a separate cropped person image, neither committed to Git. Run from repository root after checkpoint setup:

```sh
python scripts/benchmark_native_devices.py --image /path/frame.jpg --person-crop /path/crop.jpg --device cpu --output /path/cpu.json
python scripts/benchmark_native_devices.py --image /path/frame.jpg --person-crop /path/crop.jpg --device mps --output /path/mps.json
python scripts/benchmark_native_devices.py --image /path/frame.jpg --person-crop /path/crop.jpg --device mps --concurrent --output /path/mps-concurrent.json
```

The probe uses actual model forwards, verifies parameter and forward-input device placement, and records p50/p95, RSS, allocator snapshots, output arrays, and failure reasons. It is a static-image component probe, not identity verification accuracy or sustained video pipeline throughput; concurrent timings include shared device synchronization and resource contention. Compare saved arrays from identical inputs: detection counts/matched box IoU, embedding cosine distance, and per-pixel valid depth error. No kernel-level device trace or peak GPU memory is asserted. Run CPU concurrent as well. The script is newly authored and has not yet been exercised with real model weights.
