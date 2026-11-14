"""Core identity behavior using a deterministic color embedding backend."""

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
    TrackObservation,
    UnknownReason,
    VerificationStatus,
)


RED = (255, 0, 0)
GREEN = (0, 255, 0)


def config() -> IdentityConfig:
    return IdentityConfig(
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
            match_threshold=0.80,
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


def frame(
    frame_id: int,
    regions: tuple[tuple[tuple[int, int, int, int], tuple[int, int, int]], ...],
) -> IdentityFrame:
    rgb = np.zeros((20, 40, 3), dtype=np.uint8)
    for (x1, y1, x2, y2), color in regions:
        rgb[y1:y2, x1:x2] = color
    return IdentityFrame("camera", frame_id, time.perf_counter_ns(), rgb)


def observation(
    source_frame: IdentityFrame,
    track_id: int,
    bbox: tuple[int, int, int, int],
    score: float = 0.9,
) -> TrackObservation:
    x1, y1, x2, y2 = bbox
    return TrackObservation(
        track_id=track_id,
        detection_id=f"det:{source_frame.frame_id}:{track_id}",
        frame_id=source_frame.frame_id,
        t_capture_ns=source_frame.t_capture_ns,
        bbox_xyxy=bbox,
        center=((x1 + x2) / 2, (y1 + y2) / 2),
        score=score,
        observed=True,
    )


class IdentityVerifierTests(unittest.TestCase):
    def verifier(self) -> IdentityVerifier:
        return IdentityVerifier(
            config(),
            FakeIdentityBackend(),
            target_uid_factory=lambda: "target:test",
        )

    def enroll_red_target(self, verifier: IdentityVerifier) -> None:
        first = frame(0, ((((0, 0, 20, 20), RED)),))
        result = verifier.enroll(first, observation(first, 1, (0, 0, 20, 20)))
        self.assertEqual(result.target_uid, "target:test")
        self.assertEqual(result.bound_track_id, 1)
        self.assertEqual(result.gallery_size, 1)

    def test_not_enrolled_is_unknown(self) -> None:
        verifier = self.verifier()
        current = frame(0, ())
        result = verifier.verify(current, ())
        self.assertEqual(result.status, VerificationStatus.UNKNOWN)
        self.assertEqual(result.unknown_reason, UnknownReason.NOT_ENROLLED)

    def test_same_appearance_matches(self) -> None:
        verifier = self.verifier()
        self.enroll_red_target(verifier)
        current = frame(1, ((((0, 0, 20, 20), RED)),))
        result = verifier.verify(
            current,
            (observation(current, 1, (0, 0, 20, 20)),),
        )
        self.assertEqual(result.status, VerificationStatus.MATCH)
        self.assertEqual(result.candidate_track_id, 1)
        self.assertAlmostEqual(result.best_similarity, 1.0)

    def test_different_appearance_mismatches(self) -> None:
        verifier = self.verifier()
        self.enroll_red_target(verifier)
        current = frame(1, ((((0, 0, 20, 20), GREEN)),))
        result = verifier.verify(
            current,
            (observation(current, 2, (0, 0, 20, 20)),),
        )
        self.assertEqual(result.status, VerificationStatus.MISMATCH)
        self.assertAlmostEqual(result.best_similarity, 0.0)

    def test_equal_candidates_are_ambiguous(self) -> None:
        verifier = self.verifier()
        self.enroll_red_target(verifier)
        current = frame(
            1,
            (
                ((0, 0, 20, 20), RED),
                ((20, 0, 40, 20), RED),
            ),
        )
        result = verifier.verify(
            current,
            (
                observation(current, 2, (0, 0, 20, 20)),
                observation(current, 3, (20, 0, 40, 20)),
            ),
        )
        self.assertEqual(result.status, VerificationStatus.UNKNOWN)
        self.assertEqual(result.unknown_reason, UnknownReason.AMBIGUOUS)

    def test_low_score_crop_is_unknown(self) -> None:
        verifier = self.verifier()
        self.enroll_red_target(verifier)
        current = frame(1, ((((0, 0, 20, 20), RED)),))
        result = verifier.verify(
            current,
            (observation(current, 1, (0, 0, 20, 20), score=0.1),),
        )
        self.assertEqual(result.status, VerificationStatus.UNKNOWN)
        self.assertEqual(result.unknown_reason, UnknownReason.NO_VALID_CROPS)

    def test_rebind_requires_three_consecutive_matches(self) -> None:
        verifier = self.verifier()
        self.enroll_red_target(verifier)

        for frame_id in (1, 2):
            current = frame(frame_id, ((((0, 0, 20, 20), RED)),))
            result = verifier.verify(
                current,
                (observation(current, 7, (0, 0, 20, 20)),),
            )
            self.assertEqual(result.status, VerificationStatus.MATCH)
            self.assertFalse(result.rebind_approved)
            self.assertEqual(verifier.bound_track_id, 1)

        current = frame(3, ((((0, 0, 20, 20), RED)),))
        result = verifier.verify(
            current,
            (observation(current, 7, (0, 0, 20, 20)),),
        )
        self.assertTrue(result.rebind_approved)
        self.assertEqual(verifier.bound_track_id, 7)
        self.assertEqual(result.target_uid, "target:test")


if __name__ == "__main__":
    unittest.main()
