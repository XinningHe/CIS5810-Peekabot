# Legacy demo troubleshooting

This page applies to `peekabot.demo.server` and its browser patch matcher.
For the integrated YOLO/OSNet dashboard use [Debugging](recovery/DEBUGGING.md).

| Symptom | Check |
| --- | --- |
| Port 8000 busy | Stop the other service or start this server on port 8001 |
| Track disabled | Start browser capture and select a region at least 32×32 pixels |
| Region rejected or weak matching | Use a textured patch; inspect match and alternate scores |
| No route | Inspect candidate rejection reasons, map units, clearance, and budget |
| Camera marker does not move automatically | Pose is supplied; acknowledge after actual arrival |
| Old-session error | Reset/reselection invalidated a pending request; refresh state |

The fixed reference never updates from missing or ambiguous matches.
Browser webcam evidence and simulation sightlines are separate.
The matcher can fail under viewpoint changes, repeated patterns, deformation,
or large scale changes; lowering the threshold is not evidence of identity
accuracy.

The legacy server versions sessions and waypoints to reject stale actions.
Route checks cover complete segments, not just endpoints.
Python and mocked DOM/camera checks do not establish browser permissions,
physical recognition, or Docker runtime. See [Validation](recovery/VALIDATION.md)
for the main pipeline's reported evidence.
