from __future__ import annotations

import io
import json
import time

import numpy as np

from peekabot.detector import FakeDetection, FakeDetector, FramePacket
from peekabot.detector.serialization import write_jsonl


def test_jsonl_is_json_compatible() -> None:
    detector = FakeDetector((FakeDetection((0, 0, 2, 3)),))
    result = detector.detect(FramePacket(0, "s", time.perf_counter_ns(), np.zeros((4, 4, 3), dtype=np.uint8)))
    output = io.StringIO()
    write_jsonl(output, result, include_detections=True)
    value = json.loads(output.getvalue())
    assert value["status"] == "OK"
    assert value["detections"][0]["bbox_xyxy"] == [0, 0, 2, 3]

