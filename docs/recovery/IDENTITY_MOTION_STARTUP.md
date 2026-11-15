# Setup and native playback

Run commands from the repository root. The browser and native client use the
same identity and recovery modules but own separate sessions. Start only one
camera client at a time.

## Inference environment

Use Python 3.11. The versions below match the previously exercised CPU setup;
a fresh, standalone installation of this complete recipe still needs verification.
The original runtime inherited packages from an existing environment.

```sh
python3.11 -m venv .venv-runtime
.venv-runtime/bin/python -m pip install wheel 'numpy==1.26.4' 'torch==2.2.2' 'torchvision==0.17.2' 'opencv-python>=4.11,<4.12' -e '.[yolo,video,identity,web,test]'
.venv-runtime/bin/python -m pip install --no-deps --no-build-isolation 'git+https://github.com/KaiyangZhou/deep-person-reid.git@f8cd150fdf77e8d9e1ed143b7f308c2c609ded50'
.venv-runtime/bin/python -m pip check
```

Keep these constraints in the same install command so resolving extras cannot
silently replace the documented NumPy/OpenCV combination.

Torchreid is installed separately from its pinned source revision. The identity
extra supplies its prerequisites. Dependency ranges are not a lock for the full
inference runtime; inspect resolver conflicts before using the environment.

Download the OSNet checkpoint:

```sh
mkdir -p .venv-runtime/models
curl -L --fail --output .venv-runtime/models/osnet_x0_25_msmt17.pth 'https://huggingface.co/kaiyangzhou/osnet/resolve/main/osnet_x0_25_msmt17_combineall_256x128_amsgrad_ep150_stp60_lr0.0015_b64_fb10_softmax_labelsmooth_flip_jitter.pth'
shasum -a 256 .venv-runtime/models/osnet_x0_25_msmt17.pth
```

Expected SHA-256:
`cf55163d78fc44c62c82f85ab62d39f10438679b5abe8c698ae08cfa84aa6e18`.

Download YOLO weights before metrics recording:

```sh
.venv-runtime/bin/python -c "from ultralytics import YOLO; YOLO('yolo11n.pt')"
```

Allow camera access for Terminal or VS Code in macOS **Privacy & Security → Camera**.
CPU is the documented starting device; automatic MPS selection previously failed
in torchvision NMS. The web/test-only environment cannot run real inference.

## Browser

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000. Start the real pipeline, click a person box, and
declare the camera stationary only when it is fixed.
[UI and trial walkthrough](USER_GUIDE.md) explains normal operation;
[browser controls and HTTP fields](BROWSER_UI_INTEGRATION.md) describe the session.

## Native webcam

Choose a new log filename for every run:

```sh
.venv-runtime/bin/python -m peekabot.recovery.video --camera 0 --device cpu --scene configs/recovery_demo.json --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --episode-log episodes/webcam-001.system.jsonl --stationary-camera
```

| Control | Action |
| --- | --- |
| Click person box | Enroll target appearance |
| `m` | Declare camera moving; clear motion history |
| `s` | Declare camera stationary; clear motion history |
| Space | Acknowledge the current waypoint after physical arrival; disable prediction |
| `q` | Quit |

Without `--stationary-camera`, prediction starts disabled. Replace the example
scene with measured geometry for physical guidance; pixel predictions do not
update its stationary world target.

## Recorded video

Use constant-frame-rate footage:

```sh
.venv-runtime/bin/python -m peekabot.recovery.video --video recordings/trial.mp4 --device cpu --scene configs/recovery_demo.json --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --episode-log episodes/replay-001.system.jsonl
```

Add `--stationary-camera` only for footage from a fixed camera. For repeatable
headless selection, add `--headless --select-frame 30 --select-track-id 1
--output-video episodes/replay-001.avi`. Choose the frame and ID from the actual
recording; these sample values are not guaranteed to exist.

Replay uses frame index/FPS for supervisor and motion timing. Freshness uses
host monotonic decode time; live acquisition stamps are host timestamps after
capture, not camera hardware timestamps.

For recording, independent labels, and scores, use the
[metrics toolkit](../../peekabot_metrics_toolkit/README.md).
The simpler `scripts/annotate_recovery_episode.py` writes outcome sidecars for
system logs; it does not produce the toolkit's frame-level labels.

## Checks

```sh
.venv-runtime/bin/python -m pytest
.venv-runtime/bin/python scripts/smoke_browser_pipeline.py --camera 0 --frames 3
```

The smoke command does not enroll a target. See [Validation](VALIDATION.md) for
what those checks establish and [Debugging](DEBUGGING.md) for failures.
