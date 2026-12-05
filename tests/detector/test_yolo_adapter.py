from __future__ import annotations

import time
from types import SimpleNamespace

import numpy as np
import pytest

from peekabot.detector import (
    DetectionQualityFlag,
    DetectorConfig,
    DetectorStatus,
    FramePacket,
    RawDetection,
    YoloDetector,
)


def packet(frame_id: int = 0, capture_ns: int | None = None, rgb: np.ndarray | None = None) -> FramePacket:
    return FramePacket(
        frame_id=frame_id,
        source_id="camera",
        t_capture_ns=capture_ns or time.perf_counter_ns(),
        rgb=np.zeros((100, 200, 3), dtype=np.uint8) if rgb is None else rgb,
    )


def test_empty_success() -> None:
    detector = YoloDetector(DetectorConfig(), predictor=lambda _: ())
    result = detector.detect(packet())
    assert result.status is DetectorStatus.OK
    assert result.detections == ()
    assert result.error_code is None


def test_ultralytics_receives_contiguous_bgr_from_rgb_contract() -> None:
    rgb = np.array([[[10, 20, 30], [40, 50, 60]]], dtype=np.uint8)

    def predict(*, source, **_):
        np.testing.assert_array_equal(source, [[[30, 20, 10], [60, 50, 40]]])
        assert source.flags.c_contiguous
        return [SimpleNamespace(boxes=None)]

    detector = YoloDetector(DetectorConfig(), predictor=lambda _: ())
    detector._model = SimpleNamespace(predict=predict)
    detector._predictor = None
    assert detector.detect(packet(rgb=rgb)).status is DetectorStatus.OK


def test_warmup_uses_known_capture_shape() -> None:
    shapes = []

    def predict(rgb):
        shapes.append(rgb.shape)
        return ()

    config = DetectorConfig()
    detector = YoloDetector(config, predictor=predict)
    detector.warmup((1080, 1920))
    assert shapes == [(1080, 1920, 3)] * config.runtime.warmup_frames


def test_sort_filter_clip_flags_and_deterministic_ids() -> None:
    raw = (
        RawDetection((10, 10, 30, 50), 0.5, 0, "person"),
        RawDetection((30, 10, 60, 60), 0.9, 1, "bicycle"),
        RawDetection((-10, 0, 5, 10), 0.5, 0, "person"),
        RawDetection((50, 10, 70, 50), 0.8, 0, "person"),
        RawDetection((0, 0, 0, 3), 0.99, 0, "person"),
    )
    detector = YoloDetector(DetectorConfig(), predictor=lambda _: raw)
    result = detector.detect(packet(frame_id=7))
    assert [item.score for item in result.detections] == [0.8, 0.5, 0.5]
    assert [item.detection_id for item in result.detections] == [
        "det:camera:7:0",
        "det:camera:7:1",
        "det:camera:7:2",
    ]
    assert DetectionQualityFlag.BORDER_CLIPPED in result.detections[1].quality_flags


def test_invalid_frame_is_error_not_empty_ok() -> None:
    detector = YoloDetector(DetectorConfig(), predictor=lambda _: ())
    result = detector.detect(packet(rgb=np.zeros((2, 2, 3), dtype=np.float32)))
    assert result.status is DetectorStatus.ERROR
    assert result.error_code == "INVALID_FRAME"


@pytest.mark.parametrize(
    "rgb",
    (
        np.zeros((2, 2), dtype=np.uint8),
        np.zeros((2, 2, 4), dtype=np.uint8),
        np.zeros((0, 2, 3), dtype=np.uint8),
    ),
)
def test_invalid_shapes_are_errors(rgb: np.ndarray) -> None:
    detector = YoloDetector(DetectorConfig(), predictor=lambda _: ())
    result = detector.detect(packet(rgb=rgb))
    assert result.status is DetectorStatus.ERROR
    assert result.error_code == "INVALID_FRAME"


def test_model_exception_is_error() -> None:
    def fail(_: np.ndarray) -> tuple[RawDetection, ...]:
        raise RuntimeError("secret backend details")

    detector = YoloDetector(DetectorConfig(), predictor=fail)
    result = detector.detect(packet())
    assert result.status is DetectorStatus.ERROR
    assert result.error_code == "INFERENCE_FAILED"
    assert "secret backend details" not in (result.error_message or "")


def test_postprocessing_programming_error_is_not_hidden() -> None:
    detector = YoloDetector(DetectorConfig(), predictor=lambda _: (object(),))  # type: ignore[arg-type]
    with pytest.raises(AttributeError):
        detector.detect(packet())


def test_late_result_is_stale() -> None:
    detector = YoloDetector(DetectorConfig(), predictor=lambda _: ())
    result = detector.detect(packet(capture_ns=time.perf_counter_ns() - 1_000_000_000))
    assert result.status is DetectorStatus.STALE
    assert result.error_code == "STALE_RESULT"


def test_non_monotonic_frame_is_error_and_gap_counts_drops() -> None:
    detector = YoloDetector(DetectorConfig(), predictor=lambda _: ())
    assert detector.detect(packet(2)).dropped_frames_since_previous == 0
    assert detector.detect(packet(5)).dropped_frames_since_previous == 2
    result = detector.detect(packet(4))
    assert result.status is DetectorStatus.ERROR
    assert result.error_code == "NON_MONOTONIC_FRAME"


def test_close_is_idempotent() -> None:
    detector = YoloDetector(DetectorConfig(), predictor=lambda _: ())
    detector.close()
    detector.close()

