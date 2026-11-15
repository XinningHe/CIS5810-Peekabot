# Identity Verification Webcam Test Instructions

## 1. Purpose

This guide explains how to manually test Peekabot's person identity verification pipeline with a webcam. The test covers:

- click-based target enrollment;
- normal identity matching;
- mismatch and ambiguous-candidate handling;
- short occlusion recovery;
- automatic rebinding after ByteTrack assigns a new track ID;
- integration with `TargetMemory` and the recovery `Supervisor`.

Identity verification uses body appearance. It does not perform face recognition or determine a person's name.

## 2. Prerequisites

Run all commands from the repository root.

Complete the [inference setup](../docs/recovery/IDENTITY_MOTION_STARTUP.md) first. This standalone identity test uses the same `.venv-runtime` environment as the integrated dashboard. The OSNet checkpoint must exist at:

```text
.venv-runtime/models/osnet_x0_25_msmt17.pth
```

The expected checkpoint SHA-256 is:

```text
cf55163d78fc44c62c82f85ab62d39f10438679b5abe8c698ae08cfa84aa6e18
```

Verify it with:

```bash
shasum -a 256 .venv-runtime/models/osnet_x0_25_msmt17.pth
```

Before testing with another participant, explain that the application processes body-appearance features locally. Do not record or save video without the participant's knowledge and permission.

## 3. Camera Permission on macOS

If macOS has not already granted camera access:

1. Open **System Settings**.
2. Select **Privacy & Security**.
3. Select **Camera**.
4. Enable access for the application launching the test, such as Terminal or Visual Studio Code.
5. Restart that application if macOS requests it.

## 4. Start the Webcam Demo

Run:

```bash
.venv-runtime/bin/python examples/run_identity_webcam.py \
  --camera 0 \
  --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth
```

Optional configuration arguments:

```bash
.venv-runtime/bin/python examples/run_identity_webcam.py \
  --camera 0 \
  --detector-config configs/detector_baseline.yaml \
  --identity-config configs/identity_baseline.yaml \
  --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth
```

If camera index `0` is not the intended camera, try `--camera 1` or another available index.

This standalone example reads device selection from the YAML files and has no
`--device` flag. For CPU operation, make configuration copies with
`detector.device: cpu` and `backend.device: cpu`, then pass those copies through
`--detector-config` and `--identity-config`. The integrated browser dashboard
provides a CPU selector directly and is the recommended starting point.

## 5. Controls and Display

- **Left click inside a person box:** enroll that person as the target.
- **R:** clear the current target and start a new selection episode.
- **Q or Escape:** close the demo.

The window displays:

- detector status;
- target-memory status;
- identity status;
- recovery supervisor state;
- ByteTrack ID;
- target label;
- best identity similarity for the current candidate;
- enrollment and rebinding messages.

Identity statuses:

- `MATCH`: current visual evidence matches the selected target;
- `MISMATCH`: valid visual evidence was evaluated but did not match;
- `UNKNOWN`: evidence was missing, low quality, stale, failed, or ambiguous.

Supervisor states used during this test include:

- `VERIFY`: identity confirmation is in progress;
- `TRACK`: the target has received the required consecutive confirmations;
- `COAST`: the tracked target has just become unavailable;
- `PLAN`: the target has remained unavailable long enough to request recovery planning;
- `LOST`: the recovery deadline expired.

## 6. Test 1: Target Enrollment

1. Stand fully inside the camera view.
2. Wait until a green person box appears.
3. Click inside the box.
4. Remain visible for at least three processed frames.

Expected behavior:

- the UI reports that a target was enrolled;
- the selected box is labeled `TARGET`;
- the identity status becomes `MATCH` when the crop matches the reference;
- the supervisor begins in `VERIFY`;
- after three consecutive matches, the supervisor enters `TRACK`;
- the target UID remains stable during the selection episode.

Failure indicators:

- clicking produces no enrollment message;
- the wrong person's box becomes the target;
- identity immediately reports repeated `MISMATCH` while the selected person remains still and visible;
- the supervisor never leaves `VERIFY` despite consecutive matches.

## 7. Test 2: Normal Movement and Viewpoint Change

1. Complete Test 1 and remain in `TRACK`.
2. Move slowly left and right.
3. Change distance from the camera.
4. Turn partially sideways and then face the camera again.

Expected behavior:

- ByteTrack normally keeps the same track ID;
- identity remains mostly `MATCH`;
- the target trajectory continues updating only for approved observations;
- brief `UNKNOWN` results may occur for poor crops, but another person must not be selected automatically;
- similarity values may change because they are not calibrated probabilities.

Record any pose or distance that consistently causes a false rejection.

## 8. Test 3: Distractor Rejection

This test requires a second participant.

1. Enroll the original target.
2. Have the second participant enter the frame.
3. Ask both participants to stand apart.
4. Ask the second participant to move while the target remains visible.
5. Repeat with visually similar clothing if practical.

Expected behavior:

- the original target remains bound;
- the distractor is not labeled `TARGET`;
- a distractor-only candidate should normally produce `MISMATCH`;
- if the two best candidates have similar scores, the identity result should become `UNKNOWN` rather than selecting one unsafely;
- no automatic rebind should occur for the distractor.

A rebind to the distractor is a false acceptance and must be recorded as a test failure.

## 9. Test 4: Short Occlusion

1. Enter `TRACK` with the selected target.
2. Briefly cover part of the target's body or walk behind another person.
3. Restore a clear view before the track buffer expires.

Expected behavior:

- identity may temporarily become `UNKNOWN` or `MISMATCH`;
- the supervisor may move from `TRACK` to `COAST` or `VERIFY`;
- movement guidance must not be enabled during identity uncertainty;
- when clear evidence returns, consecutive matches restore `TRACK`;
- the distractor must not be rebound as the target.

## 10. Test 5: Automatic Track-ID Rebinding

This test verifies the main ReID feature.

1. Enroll the target and wait for `TRACK`.
2. Note the current ByteTrack ID shown in the UI.
3. Have the target leave the camera view.
4. Keep the target outside the view for more than 90 processed frames so the original ByteTrack entry expires.
5. Have the same target re-enter with a clear full-body view.
6. Watch the identity and supervisor states for several frames.

Expected state sequence:

```text
TRACK
-> COAST or PLAN
-> VERIFY
-> three consecutive identity matches
-> automatic rebind from the old track ID to the new track ID
-> TRACK
```

Expected behavior:

- the returning person receives a new ByteTrack ID;
- the UI reports `rebound target ID <old> -> <new>`;
- rebinding is not approved from a single recovery-frame match;
- the target UID does not change;
- the target trajectory is preserved across the approved rebind;
- observations from an unconfirmed candidate are not added to target history.

## 11. Test 6: Reset and New Target

1. Press **R** while a target is selected.
2. Confirm that the target label disappears.
3. Click a different person.

Expected behavior:

- the old target UID, tracker binding, gallery, trajectory, and pending confirmation streak are cleared;
- the supervisor returns to `IDLE` after reset;
- clicking a new person starts a fresh `VERIFY` episode;
- no evidence from the previous target is reused.

## 12. Troubleshooting

### Camera does not open

- Confirm macOS camera permission.
- Close other applications using the camera.
- Try another camera index, such as `--camera 1`.

### Detector always reports `STALE`

CPU inference may exceed the detector's default 0.20-second freshness horizon. For functional testing only, edit `configs/detector_baseline.yaml`:

```yaml
runtime:
  stale_after_s_from_capture: 1.00
```

Restore or recalibrate the value after measuring real latency. Do not treat the larger debug horizon as a final performance result.

### Identity always reports `STALE_FRAME`

For functional testing only, increase the identity horizon in `configs/identity_baseline.yaml`:

```yaml
runtime:
  stale_after_s_from_capture: 1.00
```

Then benchmark the complete pipeline before selecting a final value.

### Identity always reports `MISMATCH`

- Reset and enroll again with a larger, clearer body crop.
- Make sure the target is not heavily clipped by the image border.
- Verify that the expected MSMT17 checkpoint is loaded.
- Confirm that the displayed frame and detector frame use the same orientation.
- Treat `match_threshold: 0.65` as a starting value, not a final calibrated threshold.

### Identity frequently reports `UNKNOWN`

- Check whether person boxes meet the minimum crop dimensions.
- Keep the full body in view.
- Avoid severe border clipping and overlapping people during enrollment.
- Check whether top candidates have similar appearance scores.
- Inspect the displayed detector and identity statuses for stale or unavailable evidence.

### Tracker import reports that `lap` is missing

Install the declared YOLO/tracker dependencies:

```bash
.venv-runtime/bin/pip install -e '.[yolo]'
```

## 13. Test Record

For each test, record:

- date and machine;
- camera resolution if known;
- detector and identity configuration IDs;
- checkpoint SHA-256;
- participant count;
- test scenario;
- expected result;
- observed result;
- pass/fail;
- incorrect rebinds;
- false mismatches;
- ambiguous or unknown cases;
- relevant screenshots or local video references, if participants approved recording.

Do not report similarity as an identity probability. Record the raw score and the configured threshold separately.
