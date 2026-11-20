"""Injected model checks for channel order/alignment; not model accuracy."""

import time
from types import SimpleNamespace

import numpy as np

from peekabot.depth.backend import MetricBackend
from peekabot.depth.contracts import Frame


def test_full_rgb_frame_remains_rgb_and_depth_is_not_normalized():
    class Identity:
        def __call__(self, data):
            return data

    class Channels:
        def __call__(self, data):
            return {"image": data["image"].transpose(2, 0, 1).copy()}

    backend = MetricBackend.__new__(MetricBackend)
    backend.device = "cpu"
    backend.input_size = 518
    backend.checkpoint_id = "injected-test"
    backend.transforms = SimpleNamespace(
        Resize=lambda *a, **kw: Identity(),
        NormalizeImage=lambda **kw: Identity(),
        PrepareForNet=Channels,
    )
    # Red RGB input must arrive in channel0; no BGR swap or depth display scaling.
    backend.model = lambda tensor: tensor[:, 0] * 3 + 2
    rgb = np.zeros((20, 30, 3), np.uint8)
    rgb[:, :, 0] = 255
    f = Frame("r", "s", 0, time.perf_counter_ns(), "camera", rgb)
    result = backend.infer(f)
    assert np.allclose(result.z_m, 5) and result.z_m.shape == (20, 30)
