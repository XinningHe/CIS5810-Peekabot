"""Person crop geometry and quality-gate tests."""

import unittest

import numpy as np

from peekabot.identity import CropSettings, IdentityFrame, TrackObservation
from peekabot.identity.crop import extract_person_crop


def frame(frame_id: int = 1) -> IdentityFrame:
    rgb = np.arange(100 * 100 * 3, dtype=np.uint8).reshape(100, 100, 3)
    return IdentityFrame("camera", frame_id, frame_id + 1, rgb)


def observation(
    source_frame: IdentityFrame,
    bbox: tuple[float, float, float, float],
    score: float = 0.9,
    observed: bool = True,
) -> TrackObservation:
    x1, y1, x2, y2 = bbox
    return TrackObservation(
        track_id=4,
        detection_id="det:4",
        frame_id=source_frame.frame_id,
        t_capture_ns=source_frame.t_capture_ns,
        bbox_xyxy=bbox,
        center=((x1 + x2) / 2, (y1 + y2) / 2),
        score=score,
        observed=observed,
    )


def settings(**changes: object) -> CropSettings:
    values = dict(
        horizontal_padding_fraction=0.0,
        vertical_padding_fraction=0.0,
        minimum_width_px=1,
        minimum_height_px=1,
        minimum_area_px=1,
        minimum_detector_score=0.25,
        maximum_border_clip_fraction=0.35,
    )
    values.update(changes)
    return CropSettings(**values)  # type: ignore[arg-type]


class PersonCropTests(unittest.TestCase):
    def test_padding_and_integer_bounds(self) -> None:
        source = frame()
        crop = extract_person_crop(
            source,
            observation(source, (20, 20, 40, 60)),
            settings(
                horizontal_padding_fraction=0.10,
                vertical_padding_fraction=0.10,
            ),
        )
        self.assertIsNotNone(crop)
        assert crop is not None
        self.assertEqual(crop.bbox_xyxy, (18, 16, 42, 64))
        self.assertEqual(crop.rgb.shape, (48, 24, 3))
        self.assertTrue(crop.rgb.flags.c_contiguous)

    def test_border_clip_threshold(self) -> None:
        source = frame()
        track = observation(source, (-10, 10, 30, 50))
        self.assertIsNone(
            extract_person_crop(
                source,
                track,
                settings(maximum_border_clip_fraction=0.20),
            )
        )

        crop = extract_person_crop(
            source,
            track,
            settings(maximum_border_clip_fraction=0.30),
        )
        self.assertIsNotNone(crop)
        assert crop is not None
        self.assertAlmostEqual(crop.border_clip_fraction, 0.25)
        self.assertAlmostEqual(crop.quality, 0.9 * 0.75)

    def test_low_score_and_predicted_only_are_rejected(self) -> None:
        source = frame()
        self.assertIsNone(
            extract_person_crop(
                source,
                observation(source, (0, 0, 20, 20), score=0.2),
                settings(),
            )
        )
        self.assertIsNone(
            extract_person_crop(
                source,
                observation(source, (0, 0, 20, 20), observed=False),
                settings(),
            )
        )

    def test_minimum_geometry_is_enforced(self) -> None:
        source = frame()
        track = observation(source, (0, 0, 10, 20))
        self.assertIsNone(
            extract_person_crop(
                source,
                track,
                settings(minimum_width_px=11),
            )
        )
        self.assertIsNone(
            extract_person_crop(
                source,
                track,
                settings(minimum_area_px=201),
            )
        )

    def test_observation_must_match_frame(self) -> None:
        source = frame(1)
        other = frame(2)
        with self.assertRaisesRegex(ValueError, "does not belong"):
            extract_person_crop(
                other,
                observation(source, (0, 0, 20, 20)),
                settings(),
            )


if __name__ == "__main__":
    unittest.main()
