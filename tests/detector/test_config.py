from __future__ import annotations

import math

import pytest

from peekabot.detector import DetectorConfig, DetectorSettings
from peekabot.detector.errors import ConfigurationError


def test_defaults_are_stable() -> None:
    config = DetectorConfig()
    assert config.detector.model_id == "yolo11n.pt"
    assert config.detector.allowed_class_ids == (0,)
    assert config.config_id("cpu") == config.config_id("cpu")
    assert config.config_id("cpu") != config.config_id("cuda:0")


def test_unknown_fields_fail() -> None:
    with pytest.raises(ConfigurationError, match="unsupported detector field"):
        DetectorConfig.from_mapping({"detector": {"mystery": True}})


def test_invalid_threshold_fails() -> None:
    with pytest.raises(ConfigurationError):
        DetectorConfig.from_mapping({"detector": {"confidence_threshold": 2.0}})


def test_nonfinite_and_wrong_types_fail() -> None:
    with pytest.raises(ConfigurationError):
        DetectorConfig.from_mapping({"quality": {"minimum_box_area_px": math.nan}})
    with pytest.raises(ConfigurationError):
        DetectorConfig.from_mapping({"runtime": {"warmup_frames": True}})


def test_baseline_yaml_loads() -> None:
    config = DetectorConfig.from_yaml("configs/detector_baseline.yaml")
    assert config.detector.allowed_class_ids == (0,)


def test_direct_python_config_normalizes_class_list() -> None:
    settings = DetectorSettings(allowed_class_ids=[0, 2])
    config = DetectorConfig(detector=settings)
    assert config.detector.allowed_class_ids == (0, 2)

