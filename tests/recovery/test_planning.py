"""Validate entire route segments, inaccessible goals and determinism."""
import unittest
from peekabot.recovery import Point, Rect, Scene
from peekabot.recovery.geometry import traversable
from peekabot.recovery.planning import path_length, plan_path


class PlanningTests(unittest.TestCase):
    def test_direct_route_and_identical_endpoints(self):
        scene = Scene(obstacles=())
        self.assertEqual(plan_path(scene, scene.camera, scene.camera), (scene.camera,))
        self.assertEqual(plan_path(scene, scene.camera, scene.target), (scene.camera, scene.target))

    def test_safe_repeatable_detour(self):
        scene = Scene()
        path = plan_path(scene, scene.camera, scene.target)
        self.assertIsNotNone(path)
        self.assertEqual(path[0], scene.camera)
        self.assertEqual(path[-1], scene.target)
        self.assertTrue(all(traversable(scene, a, b) for a, b in zip(path, path[1:])))
        self.assertGreater(path_length(path), 1.9)
        self.assertEqual(path, plan_path(scene, scene.camera, scene.target))

    def test_blocked_and_invalid_endpoints(self):
        scene = Scene(obstacles=(Rect(0, 1.1, 4, 1.7),))
        self.assertIsNone(plan_path(scene, scene.camera, scene.target))
        self.assertIsNone(plan_path(Scene(), Point(2, 1.4), Point(1, 1)))


if __name__ == "__main__":
    unittest.main()
