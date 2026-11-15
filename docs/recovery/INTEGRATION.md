# Map service and external evidence

For the integrated real-camera dashboard, use [Setup](IDENTITY_MOTION_STARTUP.md).
This guide covers camera-free simulation and the legacy external-evidence adapter.

## Map-only environment

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[web,test]'
.venv/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000. Reset map simulation, select the target, wait for
TRACK, then move to the occluded view and acknowledge waypoints. Positive
evidence comes from a map-sightline oracle; no computer vision is running.

`requirements/recovery.lock` records an earlier Python 3.12 web/test dependency
closure. It is not a full inference lock.

## Docker

The repository contains two different services:

| Compose file | Entry point | Purpose |
| --- | --- | --- |
| `compose.recovery.integration.yaml` | `peekabot.web.app:app` | FastAPI map/dashboard; the image installs web/test dependencies only |
| `compose.recovery.yaml` | `peekabot.demo.server` | Legacy standard-library patch-matching demo |

Both bind host loopback port 8000; run one at a time. Neither configuration
passes the Mac camera into Docker. The FastAPI image cannot run real inference
without additional model dependencies and source access.

```sh
docker compose -f compose.recovery.integration.yaml up --build
```

In a second terminal:

```sh
docker compose -f compose.recovery.integration.yaml exec recovery python scripts/smoke_recovery_map.py
docker compose -f compose.recovery.integration.yaml logs -f recovery
docker compose -f compose.recovery.integration.yaml down
```

Inside the service container, state is at http://127.0.0.1:8000/api/v1/state.
Docker builds/runtime still need validation. The FastAPI Dockerfile gates the image on the tests copied into it. Video tests
can be skipped without OpenCV, and the metrics toolkit is not copied into this
image; that gate is not equivalent to the full inference-environment suite.

## External evidence

`TrackerRecoveryBridge` accepts a current selected track plus explicit identity
approval. Unavailable detector/tracker output ticks the watchdog; a valid missing
target is unconfirmed. The production identity path uses `IdentityRecoveryBridge`
instead, with OSNet evidence and approved rebinding.

The older operator-assisted client requires a running map service:

```sh
.venv-runtime/bin/python examples/run_recovery_tracking_webcam.py --camera 0 --url http://localhost:8000
```

It resets the external session. Click a person; `v` provides a short approval
window, Space acknowledges arrival, and `q` quits. Same-ID continuation after
TRACK is a demonstration proxy. It is not automatic identity verification and
must not be used as evidence of OSNet reacquisition performance.

See [API](API.md) for request fields and [Legacy demo](../../README_Recovery_Demo.md)
for the independent patch-matching UI.
