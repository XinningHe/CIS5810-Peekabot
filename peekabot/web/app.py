"""One local operator, one in-memory session, one Uvicorn worker."""

import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from shutil import rmtree
from starlette.background import BackgroundTask
from threading import RLock
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from peekabot.recovery import Point, Rect, Scene
from peekabot.recovery.controller import RecoveryController

from .pipeline import PipelineConfig, PipelineSession
from .atlas_workflow import AtlasWorkflow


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


class PipelineStartInput(EpochInput):
    """Explicitly start a server-side source with real inference and a fresh log."""

    source: Literal["webcam", "video"] = "webcam"
    camera: int = Field(default=0, ge=0, le=20)
    video_path: str = Field(default="", max_length=4096)
    checkpoint: str = Field(
        default=".venv-runtime/models/osnet_x0_25_msmt17.pth", max_length=4096
    )
    detector_config: str = "configs/detector_baseline.yaml"
    identity_config: str = "configs/identity_baseline.yaml"
    device: Literal["cpu", "auto", "mps", "cuda"] = "auto"
    stationary: StrictBool = False
    motion_policy: Literal["baseline", "gap_tolerant"] = "gap_tolerant"
    independent_preview: StrictBool = False
    camera_fps: Literal[0, 15, 24, 30, 60] = 0


class PipelineCommandInput(EpochInput):
    """Run and selection generation guards for browser pipeline mutations."""

    run_id: str


class EnrollmentInput(PipelineCommandInput):
    """Identify the exact frame/track shown when the user clicked."""

    frame_token: str
    track_id: int = Field(ge=0)


class StationaryInput(PipelineCommandInput):
    """Operator declaration, not a camera-motion estimate."""

    stationary: StrictBool


class FloorInput(PipelineCommandInput):
    """Measured floor correspondences; never an expected obstacle distance."""

    points: list[list[float]] = Field(min_length=4, max_length=32)
    image_size: list[int] = Field(min_length=2, max_length=2)
    camera_origin: list[float] = Field(min_length=2, max_length=2)


class ObstacleInput(PipelineCommandInput):
    """One manual base point or two floor-contact endpoints."""

    calibration_id: str
    pixels: list[list[float]] = Field(min_length=1, max_length=2)
    measurement_id: str = Field(min_length=1, max_length=64)


class SpatialAssumptionsInput(PipelineCommandInput):
    """Conditional hypotheses; not ground truth or detector output."""

    feet_visible: StrictBool = False
    assume_behind: StrictBool = False


class DepthInput(PipelineCommandInput):
    """Optional full-frame metric model configuration; no truth or floor inputs."""

    enabled: StrictBool
    source: str = Field(default=".depth-models/source", max_length=4096)
    checkpoint: str = Field(
        default=".depth-models/depth_anything_v2_metric_hypersim_vits.pth",
        max_length=4096,
    )
    device: Literal["auto", "cpu", "mps", "cuda"] = "auto"
    camera_path: str = Field(default="", max_length=4096)
    camera_key: str = Field(default="", max_length=256)
    max_age_s: float = Field(default=2.0, ge=0.1, le=10)
    input_size: int = Field(default=518, ge=140, le=1036)


class DepthSelectionInput(PipelineCommandInput):
    """Exact raw displayed-frame point; fixed-screen semantics, not tracking."""

    frame_token: str
    pixel: list[float] = Field(min_length=2, max_length=2)
    radius: int = Field(default=5, ge=1, le=15)


class DepthRecordInput(PipelineCommandInput):
    """Independent placement ID for an attempted sample; no truth accepted."""

    placement_id: str = Field(min_length=1, max_length=128)


def create_app(
    controller: RecoveryController | None = None,
    run_clock: bool = True,
    pipeline: PipelineSession | None = None,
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
    live = pipeline or PipelineSession()
    atlas = AtlasWorkflow(live)
    export_receipts = {}  # only server-generated exact file snapshots; bounded

    def snapshot() -> dict:
        """Caller holds lock; output current JSON state plus session epoch."""
        return (
            live.snapshot() if live.engaged else dict(session.snapshot(), epoch=epoch)
        )

    def guard(expected: str) -> None:
        """Reject delayed commands from reset or previously selected targets."""
        if expected != snapshot()["epoch"]:
            raise HTTPException(409, "Session changed; refresh state")

    def advance() -> None:
        """Advance simulation/watchdog without mutating GET semantics."""
        with lock:
            live.tick() if live.engaged else session.tick()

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
            await asyncio.to_thread(atlas.close)
            await asyncio.to_thread(live.stop)

    app = FastAPI(
        title="Peekabot live pipeline and recovery", version="0.3.0", lifespan=lifespan
    )
    studio = Path(__file__).parent / "static" / "studio"
    # Mount only the current UI. Historical assets are not web-accessible.
    app.mount("/assets/studio", StaticFiles(directory=studio), name="studio_assets")

    @app.get("/", include_in_schema=False)
    @app.get("/active-perception", include_in_schema=False)
    def ui_redirect():
        """Compatibility aliases; Studio is the only application UI."""
        return RedirectResponse("/peekabot", status_code=307,
                                headers={"Cache-Control": "no-store"})

    @app.get("/peekabot", include_in_schema=False)
    def peekabot_studio():
        """Serve the sole Peekabot workspace; always revalidate the entry page."""
        return FileResponse(studio / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/atlas/status")
    def atlas_status():
        """Return the current workflow, camera ownership and runtime state."""
        return atlas.status()

    @app.post("/api/v1/atlas/action")
    def atlas_action(body: dict):
        """Serialize workflow commands with live pipeline lifecycle changes."""
        with lock:
            try:
                return atlas.action(body)
            except (ValueError, TypeError, KeyError, OSError) as exc:
                raise HTTPException(409, str(exc)) from exc

    @app.post("/api/v1/atlas/import-video")
    async def atlas_import_video(request: Request, run: str, extension: str,
                                 keyframes: int = 12, static_room: bool = False):
        """Stream a local browser file into the active scene; no arbitrary paths."""
        limit = 512 * 1024 * 1024
        if extension not in ("mov", "mp4", "m4v", "avi"):
            raise HTTPException(415, "Choose MOV, MP4, M4V or AVI")
        if not 3 <= keyframes <= 24 or not static_room:
            raise HTTPException(409, "Choose 3–24 keyframes and confirm a static room")
        length = request.headers.get("content-length")
        if length is not None:
            try:
                length = int(length)
            except ValueError:
                raise HTTPException(400, "Invalid content length")
            if length <= 0 or length > limit:
                raise HTTPException(413, "Video must be nonempty and at most 512 MiB")
        try:
            with lock:
                atlas.validate_video_import(run)
                atlas.root.mkdir(parents=True, exist_ok=True)
            # Do not hold the app lock while awaiting upload data.
            with TemporaryDirectory(prefix=".upload-", dir=atlas.root) as temp:
                path = Path(temp) / ("room." + extension)
                total = 0
                with path.open("xb") as stream:
                    async for chunk in request.stream():
                        total += len(chunk)
                        if total > limit:
                            raise HTTPException(413, "Video exceeds 512 MiB")
                        stream.write(chunk)
                if total == 0:
                    raise HTTPException(400, "Empty video")
                with lock:
                    return atlas.import_video(run, path, keyframes)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/v1/atlas/import-scene")
    async def atlas_import_scene(request: Request, run: str = ""):
        """Import an estimated scene ZIP; publish only after complete validation."""
        from .external_scene import MAX_UPLOAD, prepare_scene
        length = request.headers.get("content-length")
        if length is not None:
            try:
                length = int(length)
            except ValueError as exc:
                raise HTTPException(400, "Invalid content length") from exc
            if not 0 < length <= MAX_UPLOAD:
                raise HTTPException(413, "Scene ZIP must be nonempty and at most 64 MiB")
        try:
            with lock:
                atlas.validate_scene_import(run)
                atlas.root.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=".scene-upload-", dir=atlas.root) as temp:
                path = Path(temp)/"scene.zip"
                staged = Path(temp)/"prepared"
                staged.mkdir()
                total = 0
                with path.open("xb") as stream:
                    async for chunk in request.stream():
                        total += len(chunk)
                        if total > MAX_UPLOAD:
                            raise HTTPException(413, "Scene ZIP exceeds 64 MiB")
                        stream.write(chunk)
                if not total:
                    raise HTTPException(400, "Empty scene archive")
                # Parsing and compression run off the event loop and outside locks.
                # Shield the worker and wait for it on cancellation before deleting staging.
                job = asyncio.create_task(asyncio.to_thread(prepare_scene, path, staged))
                try:
                    await asyncio.shield(job)
                except asyncio.CancelledError:
                    await job
                    raise
                with lock:
                    return atlas.adopt_scene_import(run, staged)
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/v1/atlas/episode")
    def atlas_episode(run: str):
        try:
            name, content = atlas.belief_log(run)
            return Response(content, media_type="application/x-ndjson",
                headers={"Cache-Control":"no-store","Content-Disposition":f'attachment; filename="{name}"'})
        except (ValueError,OSError) as exc:
            raise HTTPException(404,str(exc)) from exc

    @app.get("/api/v1/atlas/diagnostics")
    def atlas_diagnostics(run: str):
        temp=Path(mkdtemp(prefix="peekabot-debug-"))
        try:
            name,path=atlas.diagnostic_bundle(run,temp/"diagnostics.zip")
            return FileResponse(path,media_type="application/zip",filename=name,
                headers={"Cache-Control":"no-store"},background=BackgroundTask(rmtree,temp,ignore_errors=True))
        except (ValueError,OSError) as exc:
            rmtree(temp,ignore_errors=True)
            raise HTTPException(409,str(exc)) from exc

    @app.post("/api/v1/trials/export")
    async def export_trials(request: Request):
        from .trial_archive import MAX_UPLOAD,trial_archive
        if request.headers.get("content-type")!="application/octet-stream":
            raise HTTPException(415,"Expected binary recording archive input")
        with lock:
            if live.alive or atlas.busy:
                raise HTTPException(409,"Stop camera and wait for spatial tracking to stop")
        temp=Path(mkdtemp(prefix="peekabot-trial-"))
        try:
            upload=temp/"upload"
            total=0
            with upload.open("xb") as f:
                async for chunk in request.stream():
                    total+=len(chunk)
                    if total>MAX_UPLOAD:
                        raise HTTPException(413,"Recording export exceeds 512 MiB")
                    f.write(chunk)
            path=temp/"trial.zip"
            job=asyncio.create_task(asyncio.to_thread(trial_archive,upload,path,atlas.root,live.episode_dir.resolve()))
            try:
                entries=await asyncio.shield(job)
            except asyncio.CancelledError:
                await job
                raise
            upload.unlink()
            receipt=str(uuid4())
            with lock:
                if len(export_receipts)>=32:
                    export_receipts.pop(next(iter(export_receipts)))
                export_receipts[receipt]=entries
            return FileResponse(path,media_type="application/zip",filename="peekabot-trials.zip",
                headers={"Cache-Control":"no-store","X-Export-Receipt":receipt},
                background=BackgroundTask(rmtree,temp,ignore_errors=True))
        except BaseException as exc:
            rmtree(temp,ignore_errors=True)
            if isinstance(exc,(ValueError,OSError)):
                raise HTTPException(409,str(exc)) from exc
            raise

    @app.post("/api/v1/trials/clear")
    def clear_trials(receipt: str):
        from .trial_archive import clear_exported
        with lock,atlas.lock:
            if live.alive or atlas.busy:
                raise HTTPException(409,"Stop camera and spatial tracking before clearing")
            if receipt not in export_receipts:
                raise HTTPException(404,"Export receipt expired; export again before clearing")
            result=clear_exported(export_receipts[receipt])
            export_receipts.pop(receipt)
            return result

    @app.get("/api/v1/atlas/asset/{name}")
    def atlas_asset(name: str):
        """Serve an allowlisted artifact from the active scene."""
        try:
            return FileResponse(atlas.asset(name), headers={"Cache-Control":"no-store"})
        except (ValueError, OSError) as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/v1/atlas/tag/{ident}.png")
    def atlas_tag(ident: int):
        """Render a printable ArUco tag and quiet zone as a PNG."""
        if not 0 <= ident < 50:
            raise HTTPException(404, "Marker ID must be 0–49")
        try:
            import cv2
        except ImportError as exc:
            raise HTTPException(503, "OpenCV is unavailable. Run workstation setup.") from exc
        if not hasattr(getattr(cv2, "aruco", None), "generateImageMarker"):
            raise HTTPException(503, "OpenCV ArUco is unavailable. Run workstation setup.")
        dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        tag = cv2.aruco.generateImageMarker(dictionary, ident, 400)
        tag = cv2.copyMakeBorder(tag, 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=255)
        ok, encoded = cv2.imencode(".png", tag)
        if not ok:
            raise HTTPException(500, "Marker encoding failed")
        return Response(encoded.tobytes(), media_type="image/png")

    @app.get("/healthz")
    def health():
        """Output: liveness only, not physical scene/model readiness."""
        return {"status": "ok", "version": "0.3.0"}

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
            try:
                live.detach()
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            session = replacement
            epoch = str(uuid4())
            return snapshot()

    @app.post("/api/v1/select")
    def select(body: SelectionInput):
        """Input: selected-target label/current epoch. Output: VERIFY/new epoch."""
        nonlocal epoch
        with lock:
            guard(body.epoch)
            if live.engaged:
                raise HTTPException(
                    409,
                    "Click a current video person box to enroll; simulation selection is disabled",
                )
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
                if live.engaged:
                    return live.pose(body.epoch, Point(**body.position.model_dump()))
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
                if live.engaged:
                    return live.acknowledge(
                        body.epoch, body.plan_id, body.waypoint_index
                    )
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
            if live.engaged:
                raise HTTPException(
                    409, "Live evidence is owned by the identity verifier"
                )
            try:
                session.observe(body.target_confirmed, body.sequence, body.source_id)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            return snapshot()

    def pipeline_call(operation):
        """Translate rejected lifecycle/selection commands to explicit HTTP 409."""
        try:
            return operation()
        except (ValueError, OSError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/v1/pipeline/start")
    def pipeline_start(body: PipelineStartInput):
        """Start real models/camera asynchronously; subsequent polls show readiness/errors."""
        with lock:
            guard(body.epoch)
            if atlas.blocks_pipeline:
                raise HTTPException(409, "Atlas scan/calibration/reconstruction owns the workflow; wait or stop it")
            scene = replace(session.scene, camera=session.camera)
            if live.engaged:
                old = live.snapshot()
                scene = Scene(
                    **{
                        **old["scene"],
                        "target": Point(**old["scene"]["target"]),
                        "camera": Point(**old["camera"]),
                        "obstacles": tuple(
                            Rect(**r) for r in old["scene"]["obstacles"]
                        ),
                    }
                )
            config = PipelineConfig(scene=scene, **body.model_dump(exclude={"epoch"}))
            return pipeline_call(lambda: live.start(config))

    @app.post("/api/v1/pipeline/stop")
    def pipeline_stop(body: PipelineCommandInput):
        """Request release of camera/models; STOPPING never permits another acquisition."""
        return pipeline_call(lambda: live.stop(body.run_id, body.epoch))

    @app.post("/api/v1/pipeline/enroll")
    def pipeline_enroll(body: EnrollmentInput):
        """Enroll the exact displayed current observation, not a guessed tracker ID."""
        return pipeline_call(
            lambda: live.enroll(
                body.run_id, body.epoch, body.frame_token, body.track_id
            )
        )

    @app.post("/api/v1/pipeline/clear")
    def pipeline_clear(body: PipelineCommandInput):
        """Clear reference, identity, predictions, and guidance while keeping the map."""
        return pipeline_call(lambda: live.clear(body.run_id, body.epoch))

    @app.post("/api/v1/pipeline/stationary")
    def pipeline_stationary(body: StationaryInput):
        """Declare camera motion/stationarity and discard previous image velocity."""
        return pipeline_call(
            lambda: live.stationary(body.run_id, body.epoch, body.stationary)
        )

    @app.post("/api/v1/pipeline/floor")
    def pipeline_floor(body: FloorInput):
        """Calibrate a fixed floor from measured pairs; no invented metric scale."""
        return pipeline_call(
            lambda: live.calibrate_floor(
                body.run_id,
                body.epoch,
                body.points,
                body.image_size,
                body.camera_origin,
            )
        )

    @app.post("/api/v1/pipeline/obstacle")
    def pipeline_obstacle(body: ObstacleInput):
        """Project manually marked floor contact under the current calibration."""
        return pipeline_call(
            lambda: live.mark_obstacle(
                body.run_id,
                body.epoch,
                body.calibration_id,
                body.pixels,
                body.measurement_id,
            )
        )

    @app.post("/api/v1/pipeline/spatial-assumptions")
    def pipeline_assumptions(body: SpatialAssumptionsInput):
        """Declare optional floor proxy/occlusion assumptions explicitly."""
        return pipeline_call(
            lambda: live.spatial_assumptions(
                body.run_id, body.epoch, body.feet_visible, body.assume_behind
            )
        )

    @app.get("/api/v1/pipeline/live.mjpg")
    async def pipeline_live_preview(run_id: str, request: Request):
        """Native-resolution raw frames; never substitute inference annotations."""
        active, _ = live.preview_feed(run_id)
        if not active:
            raise HTTPException(409, "Independent preview unavailable")

        async def stream():
            sequence = None
            while not await request.is_disconnected():
                active, packet = live.preview_feed(run_id)
                if not active:
                    break
                if packet is not None and packet[0] != sequence:
                    sequence, _, data, _, _ = packet
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " +
                           str(len(data)).encode("ascii") + b"\r\n\r\n" + data + b"\r\n")
                await asyncio.sleep(.015)

        return StreamingResponse(stream(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store"})

    @app.get("/api/v1/pipeline/frames/{token}.jpg")
    def pipeline_frame(token: str, run_id: str):
        """Serve token-matched JPEG; no cache or substitution with a newer frame."""
        try:
            return Response(
                live.jpeg(run_id, token),
                media_type="image/jpeg",
                headers={"Cache-Control": "no-store"},
            )
        except KeyError as exc:
            raise HTTPException(404, "Frame expired; poll again") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/v1/pipeline/reference/{token}.jpg")
    def pipeline_reference(token: str, run_id: str):
        """Serve only the current selected person's reference crop."""
        try:
            return Response(
                live.jpeg(run_id, token, reference=True),
                media_type="image/jpeg",
                headers={"Cache-Control": "no-store"},
            )
        except KeyError as exc:
            raise HTTPException(404, "Reference is no longer selected") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/v1/pipeline/episode")
    def pipeline_episode(run_id: str):
        """Download this run's flushed system metadata, not raw RGB or human labels."""
        filename, content = pipeline_call(lambda: live.episode_data(run_id))
        return Response(
            content,
            media_type="application/x-ndjson",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": f'attachment; filename="{filename}"',
            },
        )

    @app.post("/api/v1/pipeline/depth")
    def configure_depth(body: DepthInput):
        """Enable/disable asynchronous metric depth; returns live status or 409."""
        fields = body.model_dump()
        return pipeline_call(lambda: live.configure_depth(**fields))

    @app.post("/api/v1/pipeline/depth/select")
    def select_depth(body: DepthSelectionInput):
        """Select a fixed raw-screen point on a fresh frame; 409 on stale source."""
        return pipeline_call(lambda: live.select_depth(**body.model_dump()))

    @app.post("/api/v1/pipeline/depth/record")
    def record_depth(body: DepthRecordInput):
        """Record attempted sample and artifacts; independent labels stay separate."""
        return pipeline_call(lambda: live.record_depth(**body.model_dump()))

    @app.get("/api/v1/pipeline/depth/export")
    def export_depth(run_id: str):
        """Download current run's attempted sample JSONL; raw artifacts stay local."""
        data = pipeline_call(lambda: live.depth_data(run_id))
        return Response(
            data,
            media_type="application/x-ndjson",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'attachment; filename="measurements.jsonl"',
            },
        )

    @app.get("/api/v1/pipeline/depth/frame.jpg")
    def depth_frame(run_id: str, frame_id: int, selection_id: str):
        """Exact source image for range metadata; reject old run/frame/selection."""
        data = pipeline_call(lambda: live.depth_image(run_id, frame_id, selection_id))
        return Response(
            data, media_type="image/jpeg", headers={"Cache-Control": "no-store"}
        )

    return app


app = create_app()
