"""Compose recovery modules through public interfaces; no detector dependency."""

import logging
from dataclasses import asdict, replace
from math import atan2
from time import perf_counter
from typing import Callable

from peekabot.state_machine import State, Supervisor

from .contracts import Point, Scene
from .geometry import free, traversable, visible
from .viewpoints import RecoveryPlan, choose_viewpoint

LOGGER = logging.getLogger(__name__)


class RecoveryController:
    """Single-operator recovery session, using supplied metric geometry.

    Args:
        scene: Immutable known map; default starts at a visible scan position.
        mode: 'simulation' uses map LOS as evidence; 'external' accepts evidence.
        clock: Monotonic seconds, injectable for deterministic tests.
        supervisor: Optional configured lifecycle instance.

    Threading: caller must serialize all methods. The REST service owns a lock.
    This controller never interprets a detection score or track ID as identity.
    """

    def __init__(
        self,
        scene: Scene | None = None,
        mode: str = "simulation",
        clock: Callable[[], float] = perf_counter,
        supervisor: Supervisor | None = None,
        episode_log=None,
    ) -> None:
        """Validate the supplied scene/mode and initialize an unselected session."""
        if mode not in ("simulation", "external"):
            raise ValueError("mode must be simulation or external")
        self.scene = scene or replace(Scene(), camera=Point(0.6, 0.5))
        if not free(self.scene, self.scene.camera):
            raise ValueError("Initial camera position violates clearance")
        self.mode = mode
        self.clock = clock
        self.supervisor = supervisor or Supervisor()
        if self.supervisor.state != State.IDLE:
            raise ValueError("Inject a fresh IDLE supervisor")
        self.camera = self.scene.camera
        self.target_id: str | None = None
        self.plan: RecoveryPlan | None = None
        self.plan_id = 0
        self.next_waypoint = 1
        self.last_sequence = -1
        self.source_id: str | None = None
        self.last_evidence = "none"
        self._last_sim_time: float | None = None
        self._reported_state = self.supervisor.state
        self.episode_log = episode_log

    def select_target(self, target_id: str = "target") -> dict:
        """Start explicit selection; return a snapshot in VERIFY.

        target_id is an upstream identifier/label, not a biometric identity.
        New selection replaces evidence history and invalidates the old route.
        """
        if not isinstance(target_id, str) or not target_id.strip():
            raise ValueError("target_id must be a nonempty string")
        self.supervisor.select_target(self.clock())
        self.target_id = target_id
        self.plan = None
        self.plan_id += 1
        self.next_waypoint = 1
        self.last_sequence = -1
        self.source_id = None
        self.last_evidence = "none"
        self._last_sim_time = None
        return self.snapshot()

    def observe(self, target_confirmed: bool, sequence: int, source_id: str) -> dict:
        """Accept fresh external selected-target evidence and return state.

        Args:
            target_confirmed: Explicit verifier/operator decision, not 'any person'.
            sequence: Strictly increasing nonnegative frame number per selection.
            source_id: Stable camera/video source within the selection.

        Missing, mismatched or ambiguous target evidence is False. Unavailable
        detector results should call tick() instead. Invalid input consumes no
        sequence. Server clock owns deadlines; caller supplies no timestamps.
        """
        if self.mode != "external":
            raise ValueError("External evidence requires external mode")
        if self.target_id is None:
            raise ValueError("Select a target before sending evidence")
        if type(target_confirmed) is not bool:
            raise ValueError("target_confirmed must be bool")
        if type(sequence) is not int or sequence < 0 or sequence <= self.last_sequence:
            raise ValueError("Stale, duplicate or invalid sequence")
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError("source_id must be nonempty")
        if self.source_id is not None and source_id != self.source_id:
            raise ValueError("Source changed; reset/select before changing cameras")
        self.supervisor.observe(target_confirmed, self.clock())
        self.source_id = source_id
        self.last_sequence = sequence
        self.last_evidence = (
            "external_identity_approved"
            if target_confirmed
            else "external_missing_or_rejected"
        )
        self._maybe_plan()
        return self.snapshot()

    def tick(self) -> dict:
        """Advance simulation or external silence/deadlines; return snapshot.

        Simulation is a LOS oracle, not camera inference. Repeated ticks at an
        identical fake-clock timestamp cannot count as additional observations.
        """
        now = self.clock()
        if self.mode == "simulation" and self.target_id is not None:
            if self._last_sim_time is None or now > self._last_sim_time:
                self.supervisor.observe(visible(self.scene, self.camera), now)
                self._last_sim_time = now
                self.last_evidence = "simulated_map_sightline"
            else:
                self.supervisor.tick(now)
        else:
            self.supervisor.tick(now)
        self._maybe_plan()
        return self.snapshot()

    def set_camera(self, position: Point) -> dict:
        """Supply a measured pose, invalidate the route, and replan during loss.

        This is not continuous localization or proof of travel. Validate the
        position before changing state. Retain the supervisor's loss deadline.
        """
        if not free(self.scene, position):
            raise ValueError("Camera position violates clearance")
        if self.episode_log:
            self.episode_log.write("operator_action", action="supply_camera_pose", position=position)
        now = self.clock()
        if self.supervisor.can_replan:
            self.supervisor.request_replan(now)
        else:
            self.supervisor.tick(now)
        self.camera = position
        self.plan = None
        self.plan_id += 1
        self.next_waypoint = 1
        self._maybe_plan()
        return self.snapshot()

    def acknowledge(self, plan_id: int, waypoint_index: int) -> dict:
        """Acknowledge one physical arrival; reject duplicates or obsolete plans.

        Args:
            plan_id: Version from current snapshot.
            waypoint_index: Current next_waypoint; index zero is route start.

        Returns:
            Snapshot with operator-supplied camera advanced to that waypoint.
        """
        self.supervisor.tick(self.clock())
        if (
            self.supervisor.state != State.MOVE
            or not self.plan
            or not self.plan.selected
        ):
            raise ValueError("No active movement plan")
        if plan_id != self.plan_id or waypoint_index != self.next_waypoint:
            raise ValueError("Stale plan or duplicate waypoint acknowledgment")
        path = self.plan.selected.path
        if self.next_waypoint >= len(path):
            raise ValueError("At destination; wait for visual confirmation")
        goal = path[self.next_waypoint]
        if not traversable(self.scene, self.camera, goal):
            raise ValueError("Waypoint segment is no longer traversable")
        if self.episode_log:
            self.episode_log.write("operator_action", action="acknowledge_waypoint",
                                   plan_id=plan_id, waypoint_index=waypoint_index, position=goal)
        self.camera = goal
        self.next_waypoint += 1
        return self.snapshot()

    def _maybe_plan(self) -> None:
        """Resolve PLAN synchronously and check the deadline at completion."""
        if self.supervisor.state == State.PLAN:
            self.snapshot()  # Record PLAN before the synchronous planner resolves it.
            self.plan = choose_viewpoint(self.scene, self.camera)
            self.plan_id += 1
            self.next_waypoint = 1
            if self.episode_log:
                self.episode_log.write("plan", plan_id=self.plan_id, plan=self.plan,
                                       coordinate_frame="world_map_metres",
                                       camera=self.camera, target=self.scene.target)
            self.supervisor.planned(self.plan.selected is not None, self.clock())

    def snapshot(self) -> dict:
        """Return JSON-ready scene, desired orientation, route and permissions.

        All world distances are metres; yaw is radians counterclockwise from +x.
        Scene.camera is configured start; camera is the current supplied pose.
        Snapshot is read-only and never contributes confirmation evidence.
        """
        state = self.supervisor.state
        if state != self._reported_state:
            if self.episode_log:
                self.episode_log.write("supervisor_transition", previous=self._reported_state,
                                       current=state, plan_id=self.plan_id)
            LOGGER.info(
                "recovery state %s -> %s", self._reported_state.value, state.value
            )
            self._reported_state = state
        instruction = {
            State.IDLE: "Select the target to begin",
            State.VERIFY: "Hold: await selected-target confirmation",
            State.TRACK: "Target confirmed; observe",
            State.COAST: "Hold: tolerate brief missing evidence",
            State.PLAN: "Computing recovery route",
            State.MOVE: "Follow the numbered route; acknowledge each arrival",
            State.LOST: "Recovery failed or expired; select again or reset",
        }[state]
        remaining = bool(
            self.plan
            and self.plan.selected
            and self.next_waypoint < len(self.plan.selected.path)
        )
        if state == State.MOVE and not remaining:
            instruction = "At destination: aim toward the remembered target"
        return {
            "mode": self.mode,
            "state": state.value,
            "target_id": self.target_id,
            "scene": asdict(self.scene),
            "camera": asdict(self.camera),
            "plan": asdict(self.plan) if self.plan else None,
            "plan_id": self.plan_id,
            "next_waypoint": self.next_waypoint,
            "movement_allowed": state == State.MOVE,
            "ack_allowed": state == State.MOVE and remaining,
            "yaw": atan2(
                self.scene.target.y - self.camera.y, self.scene.target.x - self.camera.x
            ),
            "instruction": instruction,
            "pose_source": "operator supplied",
            "target_location_source": "supplied stationary world position",
            "last_evidence": self.last_evidence,
            "last_sequence": self.last_sequence,
        }
