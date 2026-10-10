from __future__ import annotations

import numpy as np
import pytest

from peekabot.detector import Detection, DetectionFrameResult, DetectorStatus


def detection(identifier: str = "det:s:1:0", frame_id: int = 1) -> Detection:
    return Detection(identifier, frame_id, (0.0, 0.0, 5.0, 5.0), 0, 0.8, None)


def result(**changes: object) -> DetectionFrameResult:
    values = dict(
        contract_version="m1a-detector/0.1.0",
        config_id="cfg:test",
        model_id="fake",
        resolved_device="cpu",
        source_id="s",
        frame_id=1,
        t_capture_ns=1,
        t_start_ns=2,
        t_finish_ns=3,
        status=DetectorStatus.OK,
        image_width=10,
        image_height=10,
        detections=(detection(),),
        preprocess_ms=0.0,
        inference_ms=0.0,
        postprocess_ms=0.0,
        total_ms=0.0,
        dropped_frames_since_previous=0,
        error_code=None,
        error_message=None,
    )
    values.update(changes)
    return DetectionFrameResult(**values)  # type: ignore[arg-type]


def test_reject_duplicate_ids_and_mismatched_frames() -> None:
    with pytest.raises(ValueError, match="unique"):
        result(detections=(detection(), detection()))
    with pytest.raises(ValueError, match="frame_id"):
        result(detections=(detection(frame_id=2),))


def test_status_error_invariants() -> None:
    with pytest.raises(ValueError, match="OK"):
        result(error_code="BAD")
    with pytest.raises(ValueError, match="ERROR"):
        result(status=DetectorStatus.ERROR)
    with pytest.raises(ValueError, match="STALE"):
        result(status=DetectorStatus.STALE, error_code="OTHER")


def test_mask_must_match_original_image() -> None:
    item = Detection("det:s:1:0", 1, (0, 0, 5, 5), 0, 0.8, np.zeros((2, 2), dtype=bool))
    with pytest.raises(ValueError, match="mask"):
        result(detections=(item,))

