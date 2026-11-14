"""Validate scene inputs before exercising geometric operations."""
import unittest
from peekabot.recovery import Point, Rect, Scene


class ContractTests(unittest.TestCase):
    def test_default_scene(self):
        self.assertEqual(Scene().target, Point(2.0, 2.4))

    def test_invalid_geometry(self):
        factories = [
            lambda: Point(float("nan"), 0), lambda: Rect(1, 0, 0, 1),
            lambda: Scene(resolution=0), lambda: Scene(camera=Point(5, 0)),
            lambda: Scene(target=Point(2, 1.4)), lambda: Scene(width=float("inf")),
        ]
        for factory in factories:
            with self.subTest(factory=factory), self.assertRaises(ValueError):
                factory()

    def test_grid_workload_is_bounded(self):
        with self.assertRaisesRegex(ValueError, "Grid exceeds"):
            Scene(width=20, height=20, resolution=0.05)


if __name__ == "__main__":
    unittest.main()
