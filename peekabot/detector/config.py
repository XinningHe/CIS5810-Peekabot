"""Detector settings and config file loading."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping, TypeVar

from .errors import ConfigurationError
from .models import CONTRACT_VERSION


@dataclass(frozen=True)
class DetectorSettings:
    provider: str = "ultralytics"
    model_id: str = "yolo11n.pt"
    input_size: int = 640
    confidence_threshold: float = 0.10
    nms_iou_threshold: float = 0.70
    class_agnostic_nms: bool = False
    allowed_class_ids: tuple[int, ...] | list[int] = (0,)
    max_detections: int = 100
    device: str = "auto"
    half_precision: bool = False

    def __post_init__(self) -> None:
        # Store class IDs as a tuple so the config cannot change later.
        if isinstance(self.allowed_class_ids, list):
            object.__setattr__(self, "allowed_class_ids", tuple(self.allowed_class_ids))


@dataclass(frozen=True)
class QualitySettings:
    low_score_threshold: float = 0.25
    minimum_box_width_px: float = 12
    minimum_box_height_px: float = 24
    minimum_box_area_px: float = 576
    border_clip_fraction_threshold: float = 0.20


@dataclass(frozen=True)
class RuntimeSettings:
    live_queue_depth: int = 1
    stale_after_s_from_capture: float = 0.20
    warmup_frames: int = 3
    fail_fast_on_invalid_config: bool = True


@dataclass(frozen=True)
class DetectorConfig:
    contract_version: str = CONTRACT_VERSION
    detector: DetectorSettings = DetectorSettings()
    quality: QualitySettings = QualitySettings()
    runtime: RuntimeSettings = RuntimeSettings()

    def __post_init__(self) -> None:
        d, q, r = self.detector, self.quality, self.runtime
        _require_type(self.contract_version, str, "contract_version")
        for name in ("provider", "model_id", "device"):
            _require_type(getattr(d, name), str, f"detector.{name}")
        for name in ("input_size", "max_detections"):
            _require_integer(getattr(d, name), f"detector.{name}")
        for name in ("confidence_threshold", "nms_iou_threshold"):
            _require_number(getattr(d, name), f"detector.{name}")
        for name in ("class_agnostic_nms", "half_precision"):
            _require_type(getattr(d, name), bool, f"detector.{name}")
        if not isinstance(d.allowed_class_ids, tuple):
            raise ConfigurationError("detector.allowed_class_ids must be a list or tuple")
        for name in (
            "low_score_threshold",
            "minimum_box_width_px",
            "minimum_box_height_px",
            "minimum_box_area_px",
            "border_clip_fraction_threshold",
        ):
            _require_number(getattr(q, name), f"quality.{name}")
        _require_integer(r.live_queue_depth, "runtime.live_queue_depth")
        _require_number(r.stale_after_s_from_capture, "runtime.stale_after_s_from_capture")
        _require_integer(r.warmup_frames, "runtime.warmup_frames")
        _require_type(r.fail_fast_on_invalid_config, bool, "runtime.fail_fast_on_invalid_config")
        if self.contract_version != CONTRACT_VERSION:
            raise ConfigurationError(f"unsupported contract_version: {self.contract_version}")
        if d.provider != "ultralytics":
            raise ConfigurationError(f"unsupported detector provider: {d.provider}")
        if not d.model_id.strip() or d.input_size <= 0 or d.max_detections <= 0:
            raise ConfigurationError("model_id must be nonempty; input_size and max_detections must be positive")
        if not 0 <= d.confidence_threshold <= 1 or not 0 <= d.nms_iou_threshold <= 1:
            raise ConfigurationError("detector thresholds must be in [0, 1]")
        if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in d.allowed_class_ids):
            raise ConfigurationError("allowed_class_ids must contain nonnegative integers")
        if len(set(d.allowed_class_ids)) != len(d.allowed_class_ids):
            raise ConfigurationError("allowed_class_ids must not contain duplicates")
        if not d.device.strip():
            raise ConfigurationError("device must be nonempty")
        if not 0 <= q.low_score_threshold <= 1 or not 0 <= q.border_clip_fraction_threshold <= 1:
            raise ConfigurationError("quality thresholds must be in [0, 1]")
        if min(q.minimum_box_width_px, q.minimum_box_height_px, q.minimum_box_area_px) < 0:
            raise ConfigurationError("minimum box dimensions and area must be nonnegative")
        if r.live_queue_depth != 1:
            raise ConfigurationError("this contract requires live_queue_depth=1")
        if r.stale_after_s_from_capture <= 0 or r.warmup_frames < 0:
            raise ConfigurationError("stale horizon must be positive and warmup_frames nonnegative")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "DetectorConfig":
        _reject_unknown(value, cls, "root")
        detector_value = _mapping(value.get("detector", {}), "detector")
        quality_value = _mapping(value.get("quality", {}), "quality")
        runtime_value = _mapping(value.get("runtime", {}), "runtime")
        _reject_unknown(detector_value, DetectorSettings, "detector")
        _reject_unknown(quality_value, QualitySettings, "quality")
        _reject_unknown(runtime_value, RuntimeSettings, "runtime")
        if "allowed_class_ids" in detector_value:
            detector_value = dict(detector_value)
            ids = detector_value["allowed_class_ids"]
            if not isinstance(ids, (list, tuple)):
                raise ConfigurationError("detector.allowed_class_ids must be a list")
            detector_value["allowed_class_ids"] = tuple(ids)
        try:
            return cls(
                contract_version=value.get("contract_version", CONTRACT_VERSION),
                detector=DetectorSettings(**detector_value),
                quality=QualitySettings(**quality_value),
                runtime=RuntimeSettings(**runtime_value),
            )
        except TypeError as exc:
            raise ConfigurationError(f"invalid configuration value: {exc}") from exc

    @classmethod
    def from_yaml(cls, path: str | Path) -> "DetectorConfig":
        try:
            import yaml
        except ImportError as exc:
            raise ConfigurationError("PyYAML is required to load YAML configuration") from exc
        with Path(path).open("r", encoding="utf-8") as handle:
            value = yaml.safe_load(handle)
        if not isinstance(value, Mapping):
            raise ConfigurationError("configuration root must be a mapping")
        return cls.from_mapping(value)

    def config_id(self, resolved_device: str) -> str:
        # The hash changes when a setting that affects detection changes.
        payload = asdict(self)
        payload["detector"]["device"] = resolved_device
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return "cfg:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


T = TypeVar("T")


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigurationError(f"{name} must be a mapping")
    return value


def _reject_unknown(value: Mapping[str, Any], target: type[T], name: str) -> None:
    allowed = {field.name for field in fields(target)}
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ConfigurationError(f"unsupported {name} field(s): {', '.join(unknown)}")


def _require_type(value: Any, expected: type[Any], name: str) -> None:
    if not isinstance(value, expected):
        raise ConfigurationError(f"{name} must be {expected.__name__}")


def _require_integer(value: Any, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ConfigurationError(f"{name} must be int")


def _require_number(value: Any, name: str) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ConfigurationError(f"{name} must be numeric")
    if not math.isfinite(value):
        raise ConfigurationError(f"{name} must be finite")

