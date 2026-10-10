"""Convert detection results to JSON and JSONL."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any, Mapping, TextIO

from .models import DetectionFrameResult


def result_to_dict(result: DetectionFrameResult) -> dict[str, Any]:
    value = asdict(result)
    value["status"] = result.status.value
    for serialized, detection in zip(value["detections"], result.detections):
        serialized["bbox_xyxy"] = list(detection.bbox_xyxy)
        serialized["quality_flags"] = [flag.value for flag in detection.quality_flags]
        if detection.mask is not None:
            serialized["mask"] = detection.mask.tolist()
    value["detections"] = list(value["detections"])
    return value


def detector_event(result: DetectionFrameResult, versions: Mapping[str, str] | None = None) -> dict[str, Any]:
    event: dict[str, Any] = {
        "contract_version": result.contract_version,
        "config_id": result.config_id,
        "model_id": result.model_id,
        "resolved_device": result.resolved_device,
        "source_id": result.source_id,
        "frame_id": result.frame_id,
        "t_capture_ns": result.t_capture_ns,
        "t_start_ns": result.t_start_ns,
        "t_finish_ns": result.t_finish_ns,
        "status": result.status.value,
        "error_code": result.error_code,
        "detection_count": len(result.detections),
        "preprocess_ms": result.preprocess_ms,
        "inference_ms": result.inference_ms,
        "postprocess_ms": result.postprocess_ms,
        "total_ms": result.total_ms,
        "dropped_frames_since_previous": result.dropped_frames_since_previous,
    }
    if versions is not None:
        event["versions"] = dict(versions)
    return event


def write_jsonl(handle: TextIO, result: DetectionFrameResult, include_detections: bool = False) -> None:
    value = result_to_dict(result) if include_detections else detector_event(result)
    handle.write(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
    handle.flush()


def append_jsonl(path: str | Path, result: DetectionFrameResult, include_detections: bool = False) -> None:
    with Path(path).open("a", encoding="utf-8") as handle:
        write_jsonl(handle, result, include_detections)

