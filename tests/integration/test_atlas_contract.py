"""Cross-repository evidence contract smoke; no hardware or model weights.

Run explicitly with both repos installed in the same test environment:
python -c 'from atlas.perception.evidence_runtime import EvidenceSession'
python -m pytest -ra tests/integration/test_atlas_contract.py
"""
from types import SimpleNamespace

import numpy as np
import pytest

from peekabot.recovery.atlas_evidence import frame_evidence

pytest.importorskip("atlas.perception.evidence_runtime")
pytest.importorskip("cv2")
from atlas.perception.evidence_runtime import EvidenceSession
from atlas.perception.grid import FREE, VoxelMap


def test_identity_evidence_survives_occlusion_without_invented_measurements():
    scene = SimpleNamespace(meta={"map_id": "test-map"}, require_metric=lambda: None)
    voxels = VoxelMap("test-map", [-3., -3., 0.], .2,
                      np.full((30, 30, 10), FREE, dtype=np.uint8), {})
    camera = dict(map_id="test-map", pose_kind="surveyed_stationary_physical",
                  source_id="camera", image_size=[640, 480], calibration_id="cal",
                  K=[[500, 0, 320], [0, 500, 240], [0, 0, 1]],
                  distortion=[0] * 5,
                  T_WC=[[1, 0, 0, 0], [0, -1, 0, 0], [0, 0, -1, 1.5], [0, 0, 0, 1]],
                  pose_cov=(np.eye(6) * .001).tolist(), pixel_sigma=4.)
    runtime = EvidenceSession(scene, voxels, camera, mode="live",
                              max_gap_s=5., prediction_horizon_s=1.5)

    def consume(fid, stamp, observed=True):
        frame = SimpleNamespace(rgb=SimpleNamespace(shape=(480, 640, 3)),
                                source_id="camera", frame_id=fid, t_capture_ns=stamp)
        track = dict(observed=True, frame_id=fid, t_capture_ns=stamp,
                     bbox_xyxy=[280, 100, 360, 240], track_id=7) if observed else None
        payload = frame_evidence(frame, track, "person", stationary=True,
                                 feet_proxy_enabled=True, motion_ns=stamp,
                                 source_kind="webcam")
        return runtime.consume(dict(kind="atlas_frame", schema="peekabot-episode/1",
                                    episode_id="session", frame_id=fid,
                                    t_capture_ns=stamp, payload=payload), now_ns=stamp)

    first = consume(1, 1_000_000_000)
    second = consume(2, 1_200_000_000)
    assert first["status"] == second["status"] == "OBSERVED"
    missing = consume(3, 3_000_000_000, False)
    assert missing["prediction_phase"] == "search_only"
    assert missing["belief"]["observations"] == 2
    assert not missing["measurement_accepted"]
    assert "predicted_trajectory" not in missing
    recovered = consume(4, 3_200_000_000)
    assert recovered["status"] == "OBSERVED"
    assert recovered["measurement_accepted"]
    assert recovered["belief"]["observations"] == 3
    assert np.trace(np.asarray(recovered["belief"]["P"])[:2, :2]) < np.trace(
        np.asarray(missing["belief"]["P"])[:2, :2])
    assert consume(5, 8_300_000_000, False)["status"] == "UNKNOWN"
