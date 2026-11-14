"""Integration tests for identity evidence, target memory, and supervisor."""

import time
import unittest

import numpy as np

from peekabot.identity import (
    CropSettings,
    FakeIdentityBackend,
    GallerySettings,
    IdentityConfig,
    IdentityFrame,
    IdentityVerifier,
    MatchingSettings,
    RuntimeSettings,
    VerificationStatus,
)
from peekabot.state_machine import State, Supervisor
from peekabot.tracker.target_memory import TargetMemory


RED = (255, 0, 0)
GREEN = (0, 255, 0)


class IdentityPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        config = IdentityConfig(
            crop=CropSettings(
                horizontal_padding_fraction=0,
                vertical_padding_fraction=0,
                minimum_width_px=2,
                minimum_height_px=2,
                minimum_area_px=4,
                minimum_detector_score=0.25,
                maximum_border_clip_fraction=1.0,
            ),
            matching=MatchingSettings(
                match_threshold=0.8,
                ambiguity_margin=0.05,
                reacquisition_confirmations=3,
                bound_track_confirmations=1,
            ),
            gallery=GallerySettings(
                initial_target_size=1,
                maximum_size=3,
                update_threshold=0.95,
                update_minimum_margin=0.10,
                minimum_update_interval_frames=1,
            ),
            runtime=RuntimeSettings(
                stale_after_s_from_capture=10.0,
                warmup_batches=0,
            ),
        )
        self.verifier = IdentityVerifier(
            config,
            FakeIdentityBackend(),
            target_uid_factory=lambda: "target:integration",
        )
        self.target = TargetMemory()
        self.supervisor = Supervisor(confirmations=3)
        self.base_time_ns = time.perf_counter_ns()

    def identity_frame(
        self,
        frame_id: int,
        color: tuple[int, int, int],
    ) -> IdentityFrame:
        rgb = np.empty((20, 20, 3), dtype=np.uint8)
        rgb[:] = color
        return IdentityFrame(
            source_id="camera",
            frame_id=frame_id,
            t_capture_ns=self.base_time_ns + frame_id * 1_000_000,
            rgb=rgb,
        )

    @staticmethod
    def track(frame: IdentityFrame, track_id: int) -> dict[str, object]:
        return {
            "track_id": track_id,
            "detection_id": f"det:{frame.frame_id}:{track_id}",
            "frame_id": frame.frame_id,
            "t_capture_ns": frame.t_capture_ns,
            "bbox_xyxy": (0, 0, 20, 20),
            "center": (10, 10),
            "score": 0.9,
            "observed": True,
        }

    def observe(
        self,
        frame_id: int,
        track_id: int,
        color: tuple[int, int, int],
    ):
        frame = self.identity_frame(frame_id, color)
        track = self.track(frame, track_id)
        result = self.verifier.verify(frame, (track,))
        state = self.supervisor.observe(
            result.status is VerificationStatus.MATCH,
            frame.t_capture_ns / 1_000_000_000,
        )
        return result, state, track

    def enroll(self) -> None:
        frame = self.identity_frame(0, RED)
        track = self.track(frame, 1)
        enrollment = self.verifier.enroll(frame, track)
        self.target.select(track, target_uid=enrollment.target_uid)
        self.supervisor.select_target(frame.t_capture_ns / 1_000_000_000)

    def test_track_loss_and_automatic_rebind(self) -> None:
        self.enroll()

        for frame_id in (1, 2, 3):
            result, state, track = self.observe(frame_id, 1, RED)
            self.assertEqual(result.status, VerificationStatus.MATCH)
            self.target.update_verified(track)
        self.assertEqual(state, State.TRACK)
        self.assertEqual(self.target.track_id, 1)

        mismatch, state, _ = self.observe(4, 2, GREEN)
        self.assertEqual(mismatch.status, VerificationStatus.MISMATCH)
        self.assertEqual(state, State.COAST)

        for frame_id in (5, 6):
            result, state, _ = self.observe(frame_id, 7, RED)
            self.assertEqual(result.status, VerificationStatus.MATCH)
            self.assertFalse(result.rebind_approved)
            self.assertEqual(self.target.track_id, 1)
            self.assertEqual(state, State.VERIFY)

        result, state, track = self.observe(7, 7, RED)
        self.assertTrue(result.rebind_approved)
        self.target.rebind(result.candidate_track_id)
        self.target.update_verified(track)

        self.assertEqual(state, State.TRACK)
        self.assertEqual(self.target.track_id, 7)
        self.assertEqual(self.target.target_uid, "target:integration")
        self.assertEqual(self.target.history[-1]["frame_id"], 7)

    def test_reset_clears_identity_and_memory(self) -> None:
        self.enroll()
        self.verifier.clear_target()
        self.target.clear()
        self.supervisor.reset()
        self.assertIsNone(self.verifier.target_uid)
        self.assertIsNone(self.target.target_uid)
        self.assertIsNone(self.target.track_id)
        self.assertEqual(self.supervisor.state, State.IDLE)


if __name__ == "__main__":
    unittest.main()
