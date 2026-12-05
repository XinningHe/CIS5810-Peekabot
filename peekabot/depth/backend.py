"""Pinned official indoor metric DAV2 Small backend; no relative-depth imports."""

import hashlib
import importlib
import subprocess
import sys
import time
import types
from pathlib import Path
from typing import Protocol

import numpy as np

from .contracts import Camera, DepthResult, Frame

SOURCE_REVISION = "a561b849ebae10a6f5ef49e26c83cbbcd36c71bf"
WEIGHT_REVISION = "3bc65d4e14a6786a61acec16453c50e12bf5f338"
WEIGHT_SHA256 = "b782898d8a3e8be1f639de33837ed85e9b4b73e40f8f5e5cd99067588d722545"
WEIGHT_NAME = "depth_anything_v2_metric_hypersim_vits.pth"
MODEL_ID = "dav2-metric-hypersim-vits:20m:" + SOURCE_REVISION


class Backend(Protocol):
    """Replaceable single-worker backend; one full-frame inference returns aligned metres."""

    def infer(self, frame: Frame, camera: Camera | None) -> DepthResult:
        """Infer axis Z; raise actionable errors rather than synthesize depth."""
        ...


def checkpoint_hash(path):
    """SHA256 a checkpoint in bounded blocks; missing file raises FileNotFoundError."""
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class MetricBackend:
    """Load strict metric Small weights once; call only from one inference worker.

    source must be the pinned clean official Git checkout, not its relative-depth
    package. Checkpoint SHA must match the official pinned Hugging Face artifact.
    CPU/MPS/CUDA use float32. Auto selects MPS, CUDA, then CPU. Unsupported devices
    fail explicitly. No calibration
    or ground truth rescales predictions. Dependencies are loaded lazily.
    """

    def __init__(
        self,
        source=".depth-models/source",
        checkpoint=".depth-models/" + WEIGHT_NAME,
        device="cpu",
        input_size=518,
    ):
        """Validate source/weights/device, import private metric namespace, load strictly.

        Raises ValueError for source/config/device mismatch; missing dependencies
        and files retain their actionable exceptions. No network access occurs.
        """
        import torch

        if (
            type(input_size) is not int
            or not 140 <= input_size <= 1036
            or input_size % 14
        ):
            raise ValueError("Input size must be a multiple of 14 in [140,1036]")
        if device == "auto":
            if torch.backends.mps.is_available():
                device = "mps"
            else:
                device = "cuda" if torch.cuda.is_available() else "cpu"
        if (
            device not in ("cpu", "mps", "cuda")
            or (device == "mps" and not torch.backends.mps.is_available())
            or (device == "cuda" and not torch.cuda.is_available())
        ):
            raise ValueError(
                "Requested depth device is unsupported/unavailable: " + device
            )
        if not Path(checkpoint).is_file():
            raise FileNotFoundError(
                "Missing official metric weights; follow docs/recovery/DEPTH.md setup"
            )
        source = Path(source).resolve()
        if not (source / "metric_depth/depth_anything_v2/dpt.py").is_file():
            raise ValueError(
                "Missing official metric source checkout; follow depth setup"
            )
        revision = subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(source), "rev-parse", "HEAD"],
            text=True,
        ).strip()
        if (
            revision != SOURCE_REVISION
            or subprocess.run(
                [
                    "git",
                    "--no-optional-locks",
                    "-C",
                    str(source),
                    "diff",
                    "--quiet",
                    "HEAD",
                    "--",
                    "metric_depth/depth_anything_v2",
                ]
            ).returncode
        ):
            raise ValueError(
                "Metric source must match pinned clean revision " + SOURCE_REVISION
            )
        if checkpoint_hash(checkpoint) != WEIGHT_SHA256:
            raise ValueError("Wrong metric checkpoint SHA256; run documented setup")
        # A private namespace avoids colliding with the similarly named relative
        # package. Namespace is keyed by source path so separate installs cannot mix.
        alias = (
            "_peekabot_metric_" + hashlib.sha256(str(source).encode()).hexdigest()[:12]
        )
        if alias not in sys.modules:
            module = types.ModuleType(alias)
            module.__path__ = [str(source / "metric_depth/depth_anything_v2")]
            sys.modules[alias] = module
        arch = importlib.import_module(alias + ".dpt")
        self.transforms = importlib.import_module(alias + ".util.transform")
        self.model = arch.DepthAnythingV2(
            encoder="vits", features=64, out_channels=[48, 96, 192, 384], max_depth=20
        )
        self.model.load_state_dict(
            torch.load(checkpoint, map_location="cpu", weights_only=True), strict=True
        )
        self.model.eval().to(device)
        self.device, self.input_size = device, input_size
        self.checkpoint_id = WEIGHT_SHA256

    def infer(self, frame, camera=None):
        """Full RGB frame -> immutable aligned axis-Z metres and explicit validity.

        Uses official aspect-preserving cubic lower-bound resize/multiple-of-14,
        ImageNet normalization, float32 forward and bilinear align_corners=True
        restoration. RGB is already RGB (unlike upstream's BGR file helper).
        Undistortion uses the same K as point conversion; padded edges are invalid.
        No crop or per-image depth normalization is performed.
        """
        import cv2
        import torch

        if camera and (
            camera.camera_key != frame.camera_key
            or (camera.height, camera.width) != frame.rgb.shape[:2]
        ):
            raise ValueError("Camera identity/resolution does not match depth frame")
        rgb = camera.undistort(frame.rgb) if camera else frame.rgb
        edge = np.full(frame.rgb.shape[:2], 255, np.uint8)
        if camera:
            edge = camera.undistort(edge)
        t = self.transforms
        image = {"image": rgb.astype(np.float32) / 255.0}
        for transform in (
            t.Resize(
                self.input_size,
                self.input_size,
                resize_target=False,
                keep_aspect_ratio=True,
                ensure_multiple_of=14,
                resize_method="lower_bound",
                image_interpolation_method=cv2.INTER_CUBIC,
            ),
            t.NormalizeImage(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
            t.PrepareForNet(),
        ):
            image = transform(image)
        tensor = (
            torch.from_numpy(image["image"])
            .unsqueeze(0)
            .to(self.device, dtype=torch.float32)
        )
        with torch.inference_mode():
            z = self.model(tensor)
            z = (
                torch.nn.functional.interpolate(
                    z[:, None], frame.rgb.shape[:2], mode="bilinear", align_corners=True
                )[0, 0]
                .float()
                .cpu()
                .numpy()
            )
        return DepthResult(
            frame,
            z,
            np.isfinite(z) & (z > 0) & (z < 20) & (edge == 255),
            time.perf_counter_ns(),
            MODEL_ID,
            self.checkpoint_id,
            camera.calibration_id if camera else None,
            self.device,
            input_size=self.input_size,
        )
