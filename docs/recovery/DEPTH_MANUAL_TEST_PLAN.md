# Depth: manual test checklist

Run from the repo root:

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000. Use one camera client. [Setup and calibration commands](DEPTH.md).

## Before a draft PR

- [ ] Start video without enrolling a person or calibrating the floor. Enable depth.
- [ ] Select an interior surface point. Check the orange patch matches the selected point on its exact source frame; resize the browser and repeat.
- [ ] Without intrinsics, **Surface range stays unavailable**. Forward depth may appear if fresh.
- [ ] Load matching camera intrinsics. Check range appears; wrong camera/resolution must be refused. Never invent focal length.
- [ ] Select another point during inference. Previous selections must not appear as current.
- [ ] Check old results become **STALE** after 2 seconds: only labeled historical values remain; live values stay unavailable.
- [ ] Record a placement and export JSONL. Check the sample ID, PNG and raw-depth NPZ exist.
- [ ] Disable depth, stop/restart video, and test recorded-video EOF. Old values must disappear; ordinary tracking must still work.
- [ ] Try missing weights and a surface/background boundary. Errors/rejections must be explicit, with no fabricated result.

Save brief pass/fail notes and screenshots under ignored `depth_runs/`. A blocked intrinsics check can remain pending in a **draft**.

## Before claiming accurate live ranging

- [ ] Validate camera intrinsics with unchanged resolution, zoom and framing.
- [ ] Test **12 distinct physical placements** across 1–3 m and different viewing angles, separate from development data.
- [ ] Measure optical-centre-to-selected-surface ray distance independently. Record the reference offset/uncertainty; do not use floor distance.
- [ ] Predeclare five attempts per placement at fixed intervals. Keep rejected, stale and missing attempts; repeated frames are not independent placements.
- [ ] Score separate truth labels: **MAE ≤0.25 m AND valid coverage ≥90%**. Do not tune on held-out labels.
- [ ] Replay identical video with depth off/on. Require **p95 result age ≤2 s**; report tracking FPS loss, observation gaps and memory. Also test with a person enrolled.

Recording, scoring and performance commands: [DEPTH.md](DEPTH.md).

## PR decision

**Draft:** open after the smoke checks, listing every failed/pending check.
**Ready as live ranging:** only after accuracy and performance gates pass.
**Current blockers:** physical accuracy/intrinsics unvalidated; CPU p95 age ≈2.07 s and tracking falls from 13.58 to 4.88 FPS. Docker runtime is also unvalidated.

Do not stage weights, calibration files, recordings or personal results. Nothing is committed or published by following this checklist.
