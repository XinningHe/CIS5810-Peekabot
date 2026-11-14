"""Identity configuration contract tests."""

import unittest

from peekabot.identity import GallerySettings, IdentityConfig, MatchingSettings


class IdentityConfigTests(unittest.TestCase):
    def test_defaults_are_stable(self) -> None:
        config = IdentityConfig()
        self.assertEqual(config.backend.model_id, "osnet_x0_25")
        self.assertEqual(config.matching.reacquisition_confirmations, 3)
        self.assertEqual(config.config_id("cpu"), config.config_id("cpu"))
        self.assertNotEqual(config.config_id("cpu"), config.config_id("mps"))

    def test_baseline_yaml_loads(self) -> None:
        config = IdentityConfig.from_yaml("configs/identity_baseline.yaml")
        self.assertEqual(config.backend.provider, "osnet")
        self.assertEqual(config.gallery.maximum_size, 12)

    def test_unknown_fields_fail(self) -> None:
        with self.assertRaisesRegex(ValueError, "unsupported matching field"):
            IdentityConfig.from_mapping(
                {"matching": {"match_threshold": 0.7, "mystery": True}}
            )

    def test_update_threshold_cannot_be_weaker_than_match(self) -> None:
        with self.assertRaisesRegex(ValueError, "update_threshold"):
            IdentityConfig(
                matching=MatchingSettings(match_threshold=0.8),
                gallery=GallerySettings(update_threshold=0.7),
            )

    def test_update_margin_cannot_be_weaker_than_match_margin(self) -> None:
        with self.assertRaisesRegex(ValueError, "update margin"):
            IdentityConfig(
                matching=MatchingSettings(ambiguity_margin=0.2),
                gallery=GallerySettings(update_minimum_margin=0.1),
            )

    def test_gallery_must_cover_initial_references(self) -> None:
        with self.assertRaisesRegex(ValueError, "maximum_size"):
            IdentityConfig(
                gallery=GallerySettings(
                    initial_target_size=5,
                    maximum_size=4,
                )
            )


if __name__ == "__main__":
    unittest.main()
