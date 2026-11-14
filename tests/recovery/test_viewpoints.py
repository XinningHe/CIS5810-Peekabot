"""Check viewpoint visibility, reachable paths and travel-budget rejection."""
import unittest
from peekabot.recovery import Scene, choose_viewpoint
from peekabot.recovery.geometry import free, traversable, visible


class ViewpointTests(unittest.TestCase):
    def test_shortest_feasible_viewpoint(self):
        scene = Scene()
        result = choose_viewpoint(scene, scene.camera)
        selected = result.selected
        self.assertIsNotNone(selected)
        self.assertTrue(free(scene, selected.position))
        self.assertTrue(visible(scene, selected.position))
        self.assertLessEqual(selected.cost, scene.budget)
        self.assertIsNotNone(result.yaw)
        self.assertTrue(all(traversable(scene, a, b) for a, b in zip(selected.path, selected.path[1:])))
        self.assertEqual(selected.cost, min(c.cost for c in result.candidates if c.reason == "feasible"))

    def test_budget_failure(self):
        scene = Scene(budget=.01)
        self.assertIsNone(choose_viewpoint(scene, scene.camera).selected)

    def test_invalid_sampling(self):
        with self.assertRaises(ValueError):
            choose_viewpoint(Scene(), Scene().camera, samples=100)


if __name__ == "__main__":
    unittest.main()
