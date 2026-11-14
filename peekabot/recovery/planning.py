"""Deterministic four-neighbour A* over known free space."""

from heapq import heapify, heappop, heappush
from math import ceil

from .contracts import Point, Scene
from .geometry import distance, free, traversable


def path_length(path: tuple[Point, ...]) -> float:
    """Input: ordered waypoints. Output: total segment length in metres."""
    return sum(distance(a, b) for a, b in zip(path, path[1:]))


def plan_path(scene: Scene, start: Point, goal: Point) -> tuple[Point, ...] | None:
    """Input: map, exact start/goal. Output: safe polyline or None.

    Exact endpoints connect only to visible nearby grid vertices. Each grid
    edge is collision checked; a free endpoint alone is never sufficient.
    Search is finite and bounded by Scene's grid limits. Four neighbours
    avoid diagonal corner-cutting. Collinear points are compressed afterward.
    """
    if not free(scene, start) or not free(scene, goal):
        return None
    if traversable(scene, start, goal):
        return (start,) if start == goal else (start, goal)
    h = scene.resolution
    nx, ny = ceil(scene.width / h), ceil(scene.height / h)

    def point(node):
        """Convert a discrete (x,y) grid index into world metres."""
        return Point(node[0] * h, node[1] * h)

    def links(p):
        """Connect exact point to nearby grid nodes without crossing obstacles."""
        ix, iy = round(p.x / h), round(p.y / h)
        return [
            n
            for x in range(ix - 1, ix + 2)
            for y in range(iy - 1, iy + 2)
            if 0 <= x <= nx and 0 <= y <= ny and traversable(scene, p, point(n := (x, y)))
        ]

    starts, goals = links(start), set(links(goal))
    costs = {n: distance(start, point(n)) for n in starts}
    parents = {n: None for n in starts}
    queue = [(costs[n] + distance(point(n), goal), costs[n], n) for n in starts]
    # Multiple start connectors need a heap, rather than a FIFO frontier.
    heapify(queue)
    best_node, best_cost = None, float("inf")
    while queue:
        estimate, cost, node = heappop(queue)
        if estimate >= best_cost:
            break
        if cost > costs[node] + 1e-10:
            continue
        if node in goals:
            total = cost + distance(point(node), goal)
            if total < best_cost:
                best_node, best_cost = node, total
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nxt = (node[0] + dx, node[1] + dy)
            if not (0 <= nxt[0] <= nx and 0 <= nxt[1] <= ny) or not traversable(
                scene, point(node), point(nxt)
            ):
                continue
            new = cost + h
            if new < costs.get(nxt, float("inf")) - 1e-10:
                costs[nxt], parents[nxt] = new, node
                heappush(queue, (new + distance(point(nxt), goal), new, nxt))
    if best_node is None:
        return None
    nodes = []
    while best_node is not None:
        nodes.append(point(best_node))
        best_node = parents[best_node]
    raw = [start] + list(reversed(nodes)) + [goal]
    result = []
    for p in raw:
        if result and distance(result[-1], p) < 1e-10:
            continue
        # Remove only genuinely collinear middle points, preserving safe edges.
        while len(result) >= 2:
            a, b = result[-2:]
            cross = (b.x - a.x) * (p.y - b.y) - (b.y - a.y) * (p.x - b.x)
            if abs(cross) > 1e-10 or not traversable(scene, a, p):
                break
            result.pop()
        result.append(p)
    return tuple(result)
