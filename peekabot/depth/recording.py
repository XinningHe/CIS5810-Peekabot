"""Explicit sample recording; exact RGB/depth artifacts stay out of Git."""

import json
import re
import time
from pathlib import Path

import numpy as np


def save_sample(
    folder, depth, measurement, sample_id, placement_id, raw_pixel, camera=None
):
    """Write one immutable attempted sample and append compact JSONL metadata.

    Called under the session lock or offline sequentially. PNG is the exact RGB
    input; NPY is raw float32 camera-axis metres in the declared alignment.
    Reject unsafe/duplicate filenames and empty placement IDs. No truth accepted.
    Returned paths are relative to folder; all attempts, including rejections,
    remain in measurements.jsonl. Adjacent samples are not distinct placements.
    """
    import cv2

    if (
        not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", sample_id)
        or not isinstance(placement_id, str)
        or not placement_id.strip()
    ):
        raise ValueError("Need safe unique sample ID and a placement ID")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    image = folder / (sample_id + ".png")
    raw = folder / (sample_id + ".npz")
    if image.exists() or raw.exists():
        raise ValueError("Sample already recorded")
    ok, data = cv2.imencode(".png", cv2.cvtColor(depth.frame.rgb, cv2.COLOR_RGB2BGR))
    if not ok:
        raise ValueError("Could not encode sample image")
    with image.open("xb") as f:
        f.write(data.tobytes())
    with raw.open("xb") as f:
        np.savez_compressed(f, z_m=depth.z_m, valid=depth.valid)
    now = time.perf_counter_ns()
    value = dict(
        schema="peekabot-depth-measurement/1",
        sample_id=sample_id,
        placement_id=placement_id,
        **measurement.json(),
        raw_pixel=list(raw_pixel),
        rgb_file=image.name,
        depth_file=raw.name,
        model_input_size=depth.input_size,
        camera=camera,
        depth_alignment="undistorted_image_pixels"
        if depth.calibration_id
        else "raw_image_pixels",
        age_ms=(now - depth.frame.t_capture_ns) / 1e6,
        latency_ms=(depth.t_complete_ns - depth.frame.t_capture_ns) / 1e6,
    )
    with (folder / "measurements.jsonl").open("a") as stream:
        stream.write(json.dumps(value, allow_nan=False) + "\n")
    return value
