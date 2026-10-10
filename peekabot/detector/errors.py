"""Errors used by the detector."""

from __future__ import annotations

from enum import Enum


class DetectorErrorCode(str, Enum):
    INVALID_FRAME = "INVALID_FRAME"
    NON_MONOTONIC_FRAME = "NON_MONOTONIC_FRAME"
    MODEL_LOAD_FAILED = "MODEL_LOAD_FAILED"
    DEVICE_UNAVAILABLE = "DEVICE_UNAVAILABLE"
    INFERENCE_FAILED = "INFERENCE_FAILED"
    UNSUPPORTED_CONFIGURATION = "UNSUPPORTED_CONFIGURATION"
    STALE_RESULT = "STALE_RESULT"


class DetectorError(RuntimeError):
    """Base detector error with an error code."""

    code: DetectorErrorCode

    def __init__(self, code: DetectorErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


class ConfigurationError(DetectorError):
    def __init__(self, message: str) -> None:
        super().__init__(DetectorErrorCode.UNSUPPORTED_CONFIGURATION, message)


class ModelLoadError(DetectorError):
    def __init__(self, message: str) -> None:
        super().__init__(DetectorErrorCode.MODEL_LOAD_FAILED, message)


class DeviceUnavailableError(DetectorError):
    def __init__(self, message: str) -> None:
        super().__init__(DetectorErrorCode.DEVICE_UNAVAILABLE, message)

