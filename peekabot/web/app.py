"""One local operator, one in-memory session, one Uvicorn worker."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from threading import RLock
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from peekabot.recovery import Point, Rect, Scene
from peekabot.recovery.controller import RecoveryController


class InputModel(BaseModel):
    """Reject unexpected fields and nonfinite numeric inputs."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class PointInput(InputModel):
    """A world-plane position in metres."""

    x: float
    y: float


class RectInput(InputModel):
    """A supplied closed rectangular obstacle footprint in metres."""

    xmin: float
    ymin: float
    xmax: float
    ymax: float


class SessionInput(InputModel):
    """New session configuration; unspecified fields use these defaults."""

    mode: Literal["simulation", "external"] = "simulation"
    width: float = 4.0
    height: float = 3.0
    obstacles: list[RectInput] = Field(
        default_factory=lambda: [RectInput(xmin=1.6, ymin=1.1, xmax=2.4, ymax=1.7)],
        max_length=30,
    )
    target: PointInput = Field(default_factory=lambda: PointInput(x=2, y=2.4))
    camera: PointInput = Field(default_factory=lambda: PointInput(x=0.6, y=0.5))
    clearance: float = 0.12
    resolution: float = 0.1
    budget: float = 4.0


class EpochInput(InputModel):
    """Session generation guard for all non-reset writes."""

    epoch: str


class SelectionInput(EpochInput):
    """Explicit selected target label; no image identity inference here."""

    target_id: str = Field(default="target", min_length=1, max_length=128)


class PoseInput(EpochInput):
    """Operator-supplied camera position."""

    position: PointInput


class AckInput(EpochInput):
    """Acknowledgment for exactly one route version and waypoint index."""

    plan_id: int = Field(ge=0, strict=True)
    waypoint_index: int = Field(ge=1, strict=True)


class EvidenceInput(EpochInput):
    """Explicit upstream identity decision; no image/model score accepted."""

    target_confirmed: StrictBool
    sequence: int = Field(ge=0, strict=True)
    source_id: str = Field(min_length=1, max_length=128)


def create_app(
    controller: RecoveryController | None = None, run_clock: bool = True
) -> FastAPI:
    """Build isolated service. Inject controller/disable clock for fake-time tests.

    Input: optional session controller and clock switch. Output: FastAPI app.
    HTTP mutations and clock ticks share a lock. No module accesses supervisor
    internals. Never add multiple workers without externalizing session state.
    """
    session = controller or RecoveryController()
    clock = session.clock
    epoch = str(uuid4())
    lock = RLock()

    def snapshot() -> dict:
        """Caller holds lock; output current JSON state plus session epoch."""
        return dict(session.snapshot(), epoch=epoch)

    def guard(expected: str) -> None:
        """Reject delayed commands from reset or previously selected targets."""
        if expected != epoch:
            raise HTTPException(409, "Session changed; refresh state")

    def advance() -> None:
        """Advance simulation/watchdog without mutating GET semantics."""
        with lock:
            session.tick()

    @asynccontextmanager
    async def lifespan(app):
        """Own and cleanly cancel the independent 10 Hz service clock."""

        async def periodic():
            """Run CPU planning in a worker thread and serialize with writes."""
            while True:
                await asyncio.to_thread(advance)
                await asyncio.sleep(0.1)

        task = asyncio.create_task(periodic()) if run_clock else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title="Peekabot recovery map", version="0.2.0", lifespan=lifespan)
    static = Path(__file__).parent / "static"
    app.mount("/assets", StaticFiles(directory=static), name="assets")

    @app.get("/", include_in_schema=False)
    def ui():
        """Output: map UI with simulation and external-evidence modes."""
        return FileResponse(static / "index.html")

    @app.get("/healthz")
    def health():
        """Output: liveness only, not physical scene/model readiness."""
        return {"status": "ok", "version": "0.2.0"}

    @app.get("/api/v1/state")
    def state():
        """Output: read-only snapshot; GET cannot add confirmation evidence."""
        with lock:
            return snapshot()

    @app.post("/api/v1/reset")
    def reset(body: SessionInput):
        """Input: complete/partial configuration. Output: fresh IDLE/epoch.

        Invalid replacement leaves the current session untouched. Reset is the
        explicit global operation; other mutations require an epoch guard.
        """
        nonlocal session, epoch
        try:
            scene = Scene(
                width=body.width,
                height=body.height,
                obstacles=tuple(Rect(**r.model_dump()) for r in body.obstacles),
                target=Point(**body.target.model_dump()),
                camera=Point(**body.camera.model_dump()),
                clearance=body.clearance,
                resolution=body.resolution,
                budget=body.budget,
            )
            replacement = RecoveryController(scene, body.mode, clock=clock)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with lock:
            session = replacement
            epoch = str(uuid4())
            return snapshot()

    @app.post("/api/v1/select")
    def select(body: SelectionInput):
        """Input: selected-target label/current epoch. Output: VERIFY/new epoch."""
        nonlocal epoch
        with lock:
            guard(body.epoch)
            try:
                session.select_target(body.target_id)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            epoch = str(uuid4())
            return snapshot()

    @app.post("/api/v1/pose")
    def pose(body: PoseInput):
        """Input: measured position/epoch. Output: invalidated/replanned state."""
        with lock:
            guard(body.epoch)
            try:
                session.set_camera(Point(**body.position.model_dump()))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            return snapshot()

    @app.post("/api/v1/waypoints/ack")
    def acknowledge(body: AckInput):
        """Input: epoch, plan ID, next index. Output: advanced supplied pose."""
        with lock:
            guard(body.epoch)
            try:
                session.acknowledge(body.plan_id, body.waypoint_index)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            return snapshot()

    @app.post("/api/v1/observations")
    def observe(body: EvidenceInput):
        """Input: fresh selected-target approval or missing evidence.

        Output: snapshot. Upstream owns identity decisions; service never
        infers identity from presence. HTTP 409 rejects wrong mode/order/source.
        """
        with lock:
            guard(body.epoch)
            try:
                session.observe(body.target_confirmed, body.sequence, body.source_id)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            return snapshot()

    return app


app = create_app()
