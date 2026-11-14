"""Check closed obstacle boundaries, visibility and observer clearance."""
import unittest
from peekabot.recovery import Point, Rect, Scene
from peekabot.recovery.geometry import contains, distance, free, inflate, intersects, traversable, visible


class GeometryTests(unittest.TestCase):
    def test_distance_and_inflation(self):
        self.assertEqual(distance(Point(0, 0), Point(3, 4)), 5)
        self.assertTrue(contains(inflate(Rect(1, 1, 2, 2), .1), Point(.95, 1)))
        with self.assertRaises(ValueError):
            inflate(Rect(1, 1, 2, 2), -1)

    def test_segment_intersection(self):
        cases = [
            (Point(0, 0), Point(3, 3), True),
            (Point(0, 1), Point(3, 1), True),
            (Point(0, 0), Point(3, 0), False),
            (Point(1.5, 1.5), Point(1.5, 1.5), True),
            (Point(0, 0), Point(0, 0), False),
        ]
        for a, b, expected in cases:
            with self.subTest(a=a, b=b):
                self.assertEqual(intersects(a, b, Rect(1, 1, 2, 2)), expected)
                self.assertEqual(intersects(b, a, Rect(1, 1, 2, 2)), expected)

    def test_visibility_and_traversability(self):
        scene = Scene()
        self.assertTrue(free(scene, scene.camera))
        self.assertFalse(free(scene, Point(0, 0)))
        self.assertFalse(visible(scene, scene.camera))
        self.assertTrue(visible(scene, Point(1, 2)))
        self.assertFalse(traversable(scene, scene.camera, scene.target))
        self.assertTrue(traversable(scene, Point(.5, .5), Point(.5, 2.5)))


if __name__ == "__main__":
    unittest.main()
