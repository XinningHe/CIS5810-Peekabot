# Peekabot M1A Frame Detector Technical Specification

**Status:** Detector-only implementation specification  
**Contract version:** `m1a-detector/0.1.0`  
**Owner:** Object detection developer  
**Immediate consumer:** M1B ByteTrack association, owned by the tracking developer

## 1. Purpose

M1A performs independent object detection on each input frame. It converts one timestamped RGB frame into zero or more current-frame detections plus timing, configuration, and error metadata.

```text
FramePacket -> M1A YOLO Detector -> DetectionFrameResult -> M1B ByteTrack
```

M1A is stateless with respect to target identity and tracking history. Every emitted detection must be supported by pixels in the current frame.

### Compatibility with the project API contract

This specification is an additive internal split of the existing `M1 PerceptionBackend`; it does not replace the project-level contract. The existing `FramePacket` and `Detection` field names and meanings remain authoritative. `DetectionFrameResult` is a new internal handoff wrapper between M1A and M1B. After tracking, M1B must compose the original project-level `PerceptionResult`, including both `detections` and `tracks`.

Compatibility rules:

- Existing fields are not renamed or removed.
- Added fields are metadata/extensions and may be optional at serialization boundaries.
- M1A emits the original `Detection` shape plus additive `class_name` and `quality_flags` metadata.
- The original `Detection.mask` field remains present and is `null` for the YOLO box-only baseline.
- The original `Detection.score` name is retained; in M1A it means YOLO detector confidence.
- The original `PerceptionResult.backend_ms` remains the combined detector-plus-tracker time and is assembled by M1B/integration code.

## 2. Scope

### M1A owns

- Frame validation.
- YOLO model loading, warm-up, preprocessing, and inference.
- Detector postprocessing/NMS.
- Reversing resize/letterbox transformations.
- Validating and clipping detection boxes.
- Per-frame detection IDs.
- Detector confidence, class, and factual box-quality metadata.
- Detector timing, status, configuration identity, and errors.
- Detector-only logging and benchmark scripts.

### M1A does not own

- ByteTrack or any other temporal association.
- Track IDs, track age, track buffer, or tracker predictions.
- Whether a detection belongs to the selected target.
- Persistent `target_uid`.
- ReID/appearance similarity.
- Reacquisition verification.
- Belief prediction, camera motion, state transitions, memory, or guidance.

### Core invariant

```text
Every M1A Detection is current-frame visual evidence.
M1A never emits predicted boxes or track IDs.
```

## 3. Baseline behavior

- Detector backend: Ultralytics YOLO11.
- Initial checkpoint: `yolo11n.pt`.
- Initial input size: 640.
- First evaluation scope: COCO `person` class.
- Input may be live webcam or prerecorded video.
- Live and recorded processing must be causal.
- One frame produces exactly one `DetectionFrameResult`.
- Zero objects is a successful result, not an error.

The model, class allow-list, thresholds, input size, and device must remain configurable.

## 4. Input contract

```python
@dataclass(frozen=True)
class FramePacket:
    frame_id: int
    source_id: str
    t_capture_ns: int
    rgb: np.ndarray  # uint8[H,W,3], RGB
```

Requirements:

- `frame_id >= 0` and increases within a source.
- `source_id` is nonempty.
- `(source_id, frame_id)` uniquely identifies a frame.
- `t_capture_ns` is a positive monotonic timestamp.
- `rgb` has dtype `uint8`, shape `[H,W,3]`, and positive dimensions.
- Channel order is RGB.
- Camera rotation and mirroring must be resolved before M1A.
- The image presented to the user and the image passed to M1A use the same orientation.

Invalid input produces an explicit detector error result or a typed exception according to the integration mode. It must not be treated as an empty detection result.

## 5. Output definitions

### 5.1 Status

```python
class DetectorStatus(str, Enum):
    OK = "OK"
    STALE = "STALE"
    ERROR = "ERROR"
```

- `OK`: inference completed successfully; detection count may be zero.
- `STALE`: valid result completed after the configured freshness horizon.
- `ERROR`: frame validation, model, device, or inference failed.

### 5.2 Quality flags

```python
class DetectionQualityFlag(str, Enum):
    LOW_SCORE = "LOW_SCORE"
    TOO_SMALL = "TOO_SMALL"
    BORDER_CLIPPED = "BORDER_CLIPPED"
```

Quality flags describe observable box properties. They do not decide target identity or whether ByteTrack should confirm a track.

### 5.3 Detection

```python
@dataclass(frozen=True)
class Detection:
    detection_id: str
    frame_id: int
    bbox_xyxy: tuple[float, float, float, float]
    class_id: int | None
    score: float
    mask: np.ndarray | None                 # bool[H,W] or null
    class_name: str | None = None           # additive metadata
    quality_flags: tuple[DetectionQualityFlag, ...] = ()
```

Requirements:

- `detection_id` is unique within `(source_id, frame_id)`.
- Recommended ID: `det:{source_id}:{frame_id}:{index}`.
- IDs are deterministic after final sorting.
- `0.0 <= score <= 1.0`.
- `score` is an uncalibrated detector confidence, not target-identity probability.
- `class_id` follows the configured checkpoint ontology; YOLO baseline detections use a non-null integer.
- The nullable `class_id` is preserved for compatibility with the project contract and future non-class backends.
- `mask` is `null` in the YOLO box-only baseline; a later segmentation backend must use an original-image-sized boolean mask or an agreed serialization adapter.
- `class_name` is additive metadata for logs/UI; machine decisions use model identity plus class ID.
- Detection inherits `source_id` and capture time from its parent result.
- A Detection must never contain a tracker-predicted box.

### 5.4 DetectionFrameResult

```python
@dataclass(frozen=True)
class DetectionFrameResult:
    contract_version: str
    config_id: str
    model_id: str
    resolved_device: str
    source_id: str
    frame_id: int
    t_capture_ns: int
    t_start_ns: int
    t_finish_ns: int
    status: DetectorStatus
    image_width: int
    image_height: int
    detections: tuple[Detection, ...]
    preprocess_ms: float
    inference_ms: float
    postprocess_ms: float
    total_ms: float
    dropped_frames_since_previous: int
    error_code: str | None
    error_message: str | None
    coordinate_frame: str = "original_image"
```

Result invariants:

- Every child detection has the same `frame_id` as its parent.
- `total_ms` covers preprocessing, inference, postprocessing, and synchronization.
- `OK` requires null error fields.
- `OK` plus `detections=[]` means successful inference with no allowed object.
- `ERROR` requires nonnull `error_code`.
- `STALE` uses `error_code="STALE_RESULT"` and must not be consumed by ByteTrack.
- Results are not reordered or applied to a different frame.

## 6. Bounding-box convention

- Format: `[x1, y1, x2, y2]`.
- Type: float in original-image pixels.
- Origin: top-left; x right; y down.
- Half-open geometry: `width=x2-x1`, `height=y2-y1`.
- Valid output satisfies:

```text
0 <= x1 < x2 <= image_width
0 <= y1 < y2 <= image_height
```

- Undo all detector resize/letterbox transforms before emission.
- Clip boxes to original image bounds.
- Do not emit zero-area, NaN, infinite, or reversed boxes.
- Do not round box coordinates to integers in the API.
- Sorting must be deterministic: descending score, then class ID, then box coordinates.

## 7. Detector configuration

Proposed starting configuration:

```yaml
contract_version: "m1a-detector/0.1.0"

detector:
  provider: "ultralytics"
  model_id: "yolo11n.pt"
  input_size: 640
  confidence_threshold: 0.10
  nms_iou_threshold: 0.70
  class_agnostic_nms: false
  allowed_class_ids: [0]
  max_detections: 100
  device: "auto"
  half_precision: false

quality:
  low_score_threshold: 0.25
  minimum_box_width_px: 12
  minimum_box_height_px: 24
  minimum_box_area_px: 576
  border_clip_fraction_threshold: 0.20

runtime:
  live_queue_depth: 1
  stale_after_s_from_capture: 0.20
  warmup_frames: 3
  fail_fast_on_invalid_config: true
```

These are initial values, not benchmark conclusions.

Configuration requirements:

- Validate all fields at startup.
- Unsupported fields must fail rather than be silently ignored.
- Resolve `device:auto` once and record the selected device.
- Enable half precision only on a verified compatible device.
- Compute deterministic `config_id` from resolved behavior-changing configuration.
- Record Python, Ultralytics, inference-backend, model, and device versions.
- Record a model checksum when practical.
- M1B may require detections down to ByteTrack's low-score threshold; detector threshold changes must be coordinated with the tracking owner.

## 8. Per-frame algorithm

1. Receive and validate one `FramePacket`.
2. Check source/frame order without creating temporal tracking state.
3. Record monotonic start time.
4. Convert the RGB array to the model's required representation.
5. Apply resize/letterbox preprocessing.
6. Run YOLO inference.
7. Run configured confidence filtering and NMS/postprocessing.
8. Undo the preprocessing transform for every box.
9. Clip and validate each box.
10. Apply class allow-list.
11. Calculate factual quality flags.
12. Sort detections deterministically.
13. Assign per-frame detection IDs.
14. Synchronize accelerator timing.
15. Determine `OK`, `STALE`, or `ERROR`.
16. Validate the result invariants.
17. Return exactly one `DetectionFrameResult`.

M1A must not call ByteTrack or retain target-specific state.

## 9. Quality-flag rules

- `LOW_SCORE`: `score < quality.low_score_threshold` but detection remains above detector emission threshold.
- `TOO_SMALL`: width, height, or area is below its configured minimum.
- `BORDER_CLIPPED`: raw pre-clipping box loses more than the configured fraction when clipped to the image.

Flags do not remove detections by themselves. M1B and later modules receive the evidence and apply their own documented rules.

Invalid geometry is rejected and counted in diagnostics rather than emitted as a quality-flagged Detection.

## 10. Handoff contract with ByteTrack owner

M1A hands M1B one `DetectionFrameResult` per frame. M1B consumes only results with `status=OK`.

The handoff contains:

- source/frame identity and acquisition timestamp;
- original image dimensions;
- original-image `xyxy` boxes;
- class IDs;
- detector scores in the original `Detection.score` field;
- factual quality flags;
- detector latency/config metadata.

M1B owns:

- ByteTrack configuration and thresholds;
- conversion into the tracker library's expected tensor/array format;
- frame-rate/delta-time handling;
- backend track IDs;
- detection-to-track matching metadata;
- predicted-only track states;
- `TrackObservation[]`;
- tracker reset and track-ID lifecycle.

M1B must not infer that a detection ID persists across frames. Detection IDs are frame-local evidence IDs.

### Project-level result assembled after M1B

The M1A/M1B integration must continue to expose the original project contract:

```python
@dataclass(frozen=True)
class PerceptionResult:
    frame_id: int
    source_id: str
    detections: tuple[Detection, ...]
    tracks: tuple[TrackObservation, ...]
    backend_ms: float
    coordinate_frame: str = "original_image"
```

- `detections` are passed through from M1A without changing their IDs or meanings.
- `tracks` are produced exclusively by M1B.
- `backend_ms` measures the complete M1A-plus-M1B operation for the frame; use end-to-end monotonic timing rather than summing rounded display values.
- `coordinate_frame` remains `original_image`.
- M1A status/config/timing extensions may be retained in internal logs or an additive metadata wrapper; they must not silently change the original fields.
- An M1A `STALE` or `ERROR` result must not be presented as a normal project-level `PerceptionResult` with zero detections.

### Required joint decisions

Before integrating, M1A and M1B owners must agree on:

1. Minimum detector score M1A must retain for ByteTrack low-score association.
2. Allowed class list and whether M1B association is class-aware.
3. Behavior for `STALE` or `ERROR` frames.
4. Actual camera FPS and dropped-frame reporting.
5. Exact NumPy dtype/shape used at the in-process handoff.
6. Whether quality flags influence tracking or only logging.

Recommended in-process adapter input:

```text
boxes_xyxy: float32[N,4]
scores: float32[N]
class_ids: int64[N]
detection_ids: string[N]
```

## 11. Empty, stale, and error behavior

### Empty success

```text
status = OK
detections = []
error_code = null
```

This tells M1B that inference ran and no configured object was detected.

### Stale result

```text
status = STALE
error_code = STALE_RESULT
```

Log it, but do not feed it into ByteTrack or later state updates.

### Error result

Initial codes:

```text
INVALID_FRAME
NON_MONOTONIC_FRAME
MODEL_LOAD_FAILED
DEVICE_UNAVAILABLE
INFERENCE_FAILED
UNSUPPORTED_CONFIGURATION
STALE_RESULT
```

- Model-load, unavailable-device, and invalid-config errors fail fast at startup.
- A per-frame failure preserves source/frame context.
- Exceptions must not be converted to empty `OK` results.
- Error text must not expose secrets or full environment dumps.

## 12. Concurrency and frame dropping

- Live queue depth is one.
- A new frame may replace an older queued frame that has not started processing.
- Count dropped frames.
- Never cancel a running inference if the backend cannot do so safely.
- Completed results retain their own frame identity.
- Do not batch future frames in live mode.
- Recorded evaluation remains causal even when faster than real time.

M1A may check frame order for validation/logging, but it must not maintain object-motion or identity history.

## 13. Performance and logging

Measure:

- preprocessing latency;
- inference latency;
- postprocessing latency;
- total detector latency;
- processed FPS;
- dropped-frame rate;
- stale-result rate;
- p50 and p95 detector latency.

Initial targets:

- Correctness tests pass on CPU.
- Primary demo setup achieves at least 10 processed FPS or documents the limitation.
- Detector p95 remains below the pipeline's 200 ms validity horizon.

Each JSONL detector event records contract/config/model/device IDs, frame identity, timestamps, status/error code, detection count, latency breakdown, and dropped frames. Do not embed full images in JSONL.

## 14. Recommended code structure

```text
peekabot/
  detector/
    __init__.py
    models.py
    config.py
    backend.py
    yolo_detector.py
    coordinates.py
    quality.py
    timing.py
    errors.py
    serialization.py
  tests/detector/
    test_models.py
    test_coordinates.py
    test_empty_results.py
    test_quality_flags.py
    test_status_and_errors.py
    test_yolo_adapter.py
    test_recorded_smoke.py
configs/
  detector_baseline.yaml
examples/
  run_detector_image.py
  run_detector_video.py
  run_detector_webcam.py
  export_detector_jsonl.py
```

Follow repository conventions if the codebase already has a different layout.

## 15. Detector interface

```python
class DetectorBackend(Protocol):
    @property
    def contract_version(self) -> str: ...

    @property
    def config_id(self) -> str: ...

    def warmup(self) -> None: ...
    def detect(self, frame: FramePacket) -> DetectionFrameResult: ...
    def close(self) -> None: ...
```

- `warmup()` must not generate externally visible frame results.
- `detect()` handles exactly one frame.
- `close()` is idempotent.
- Vendor-specific YOLO objects stay inside the adapter.
- A fake detector must implement the same interface for M1B tests.

## 16. Required tests

### Contract validation

- Reject wrong dtype/shape/empty images.
- Reject invalid status/error combinations.
- Validate unique deterministic detection IDs.
- Validate all child frame IDs.

### Coordinate tests

- Undo letterbox for square and nonsquare images.
- Clip boxes at all four borders.
- Reject NaN, infinite, reversed, and zero-area boxes.
- Verify half-open width, height, center, and area calculations.

### Result tests

- Valid zero-detection frame returns empty `OK`.
- Model exception returns `ERROR`.
- Late completion returns `STALE`.
- Class filtering is deterministic.
- Final ordering and IDs are deterministic.

### Adapter smoke tests

- One known test image produces structurally valid results.
- One short recorded clip produces one result per processed frame.
- Overlay visualization aligns boxes with the original image.
- Timing fields are nonnegative and accelerator timing is synchronized.

Do not require exact confidence values across unpinned dependency versions.

## 17. Definition of done

M1A is complete when:

1. Typed input/output contracts and validation exist.
2. YOLO11 detection runs on image, recorded video, and webcam input.
3. Output boxes use verified original-image coordinates.
4. Empty, stale, and error results are distinguished.
5. Config and model identity are reproducible.
6. Detector timing and dropped-frame metrics are logged.
7. All unit and smoke tests pass.
8. A detector-only benchmark is recorded on the actual development machine.
9. A fake detector and sample results are available to the ByteTrack owner.
10. M1B consumes the handoff without depending on YOLO vendor objects.
11. No ByteTrack, persistent identity, or downstream state logic exists in M1A.

## 18. Handoff artifacts

Deliver:

- this specification;
- typed models;
- baseline detector YAML;
- YOLO adapter;
- fake detector;
- sample `DetectionFrameResult` JSONL for normal, empty, stale, and error cases;
- recorded-video and webcam examples;
- detector benchmark summary;
- dependency lock information and change log.

## 19. Instructions for a coding agent

1. Inspect the repository and follow existing conventions.
2. Implement the contracts, validators, and tests before webcam integration.
3. Do not add ByteTrack or tracking state to M1A.
4. Keep Ultralytics APIs behind `DetectorBackend`.
5. Verify installed Ultralytics API names and pin a compatible version.
6. Implement deterministic coordinate conversion, ordering, and IDs.
7. Create a fake detector for the tracking teammate.
8. Run unit tests and recorded smoke tests before benchmarking webcam latency.
9. Report API conflicts before changing this contract.
10. Do not claim real-time performance until actual measurements exist.

## 20. Open decisions

These do not block scaffolding but must be confirmed before final evaluation:

- Development/demo device.
- Webcam resolution and FPS.
- Final checkpoint (`yolo11n` or `yolo11s`).
- Person-only versus additional YOLO classes.
- Final detector threshold agreed with ByteTrack owner.
- Exact serialized schema if detector and tracker run in separate processes.

Until then, use the configurable starting values in this document.
