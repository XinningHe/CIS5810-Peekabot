# Atlas integration evidence

The browser pipeline emits one atlas_frame event per processed capture into the existing flushed episode JSONL. It contains the source ID, source kind, target UID, capture/frame provenance, original image size, stationary declaration, motion time and a nullable accepted observation. Accepted observations must be observed in the exact current frame and approved by the identity bridge. The bbox bottom is explicitly a proxy, enabled only by the existing operator feet-visible declaration and when the detection is not clipped. It is not a pose-estimated footpoint. Missing/ambiguous identity is represented by a null observation. No extrapolated pixels are exported as measurements.

The browser device default is auto (existing detector and OSNet resolvers select MPS on Apple Silicon when available). CPU/MPS/CUDA are selectable; unsupported configurations must fail visibly. Model metadata reports requested device and detector/identity resolved devices; that is not proof of all operators executing on GPU. Depth remains separately configurable. For first tests use strict MPS without silent fallback and record synchronized benchmark results on the Mac.

Launch using the existing native runtime installation and user guide:
```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```
Choose the actual camera, select the person, declare the camera stationary, calibrate the existing floor interface, then enable the feet-visible proxy. Disable the proxy when feet are occluded; the estimator cannot independently verify feet visibility yet. The Atlas companion branch feature/active-perception-e2e documents map alignment, physical pose localization and replay/live ingestion. No recordings or weights are committed.
