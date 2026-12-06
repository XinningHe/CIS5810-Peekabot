"""Local-only active perception orchestration. One job at a time."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from threading import RLock, Thread
import time
from uuid import UUID, uuid4


class AtlasWorkflow:
    """Own one active scene and coordinate jobs with Peekabot's live session."""

    def __init__(self, live, root="active_perception_runs"):
        """Initialize local storage and the shared live-pipeline reference."""
        self.live=live
        self.root=Path(root).resolve()
        self.lock=RLock()
        self.folder=None
        self.stage="idle"
        self.result="idle"
        self.error=None
        self.process=None
        self.thread=None
        self.cancel=False
        self.pose_run=None
        self.pose_generation=None
        self.camera=0
        self.scan_source='webcam'
        self.completed=set()
        self.worker=str(Path(__file__).with_name("atlas_worker.py").resolve())

    @property
    def busy(self):
        """Report whether a workflow thread still owns its resources."""
        return bool(self.thread and self.thread.is_alive())

    @property
    def blocks_pipeline(self):
        """Prevent live startup during exclusive capture or offline geometry jobs."""
        with self.lock:
            return self.busy and self.stage in ("calibrate","scan","reconstruct","align","refresh_preview","demo_grid")

    def _json(self,name,value):
        """Atomically publish JSON inside the active scene."""
        path=self.folder/name
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value,allow_nan=False))
        tmp.replace(path)

    def _read(self,name):
        """Read a scene JSON artifact once its writer has published it."""
        path=self.folder/name
        return json.loads(path.read_text()) if path.is_file() else None

    def _interpreter(self, kind):
        """Locate the executable for the requested isolated environment."""
        if kind == "atlas":
            variable = "ATLAS_PYTHON"
            defaults = (Path(".active-perception/atlas-venv/bin/python"),
                        Path("../Robotics/Atlas/.venv/bin/python"))
        else:
            variable = "MAPANYTHING_PYTHON"
            defaults = (Path(".active-perception/map-venv/bin/python"),
                        Path("../map-anything/.venv/bin/python"))
        default = next((path for path in defaults if path.is_file()), defaults[0])
        path = Path(os.environ.get(variable, str(default))).expanduser().absolute()
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ValueError(f"Missing {kind} interpreter at {path}. Run workstation setup or set {variable}.")
        return str(path)

    def _reconstruction_config(self):
        """Resolve pinned reconstruction paths and require complete model files."""
        default = Path(".active-perception/map-anything")
        if not default.is_dir():
            default = Path("../map-anything")
        source = Path(os.environ.get("MAPANYTHING_SOURCE", str(default))).expanduser().resolve()
        model = Path(os.environ.get("MAPANYTHING_MODEL", str(source/"checkpoints/map-anything-apache"))).expanduser().resolve()
        revision = os.environ.get("MAPANYTHING_REVISION")
        if not revision or not (source/"mapanything").is_dir() or not all(
            (model/name).is_file() for name in ("config.json", "model.safetensors")
        ):
            raise ValueError("Run workstation setup or configure MAPANYTHING_SOURCE, MAPANYTHING_MODEL and MAPANYTHING_REVISION.")
        return self._interpreter("map"), source, model, revision

    def _runtime(self, pipeline):
        """Report backend configuration and actual live model and frame state."""
        runtime = {}
        for name, check in (("atlas", lambda: self._interpreter("atlas")),
                            ("reconstruction", self._reconstruction_config)):
            try:
                check()
            except ValueError as exc:
                runtime[name] = {"configured": False, "detail": str(exc)}
            else:
                runtime[name] = {"configured": True}
        running = pipeline.get("status") == "running"
        runtime["live"] = {"models": pipeline.get("model_metadata") if running else None,
                           "frame_current": running and bool(pipeline.get("frame_token")) and not pipeline.get("frame_stale"),
                           "error": pipeline.get("error")}
        return runtime

    def _pose_binding_current(self, p):
        """A stale image alone does not imply the operator moved the camera."""
        return (self.pose_run is not None and "localize" in self.completed
                and p.get("status")=="running" and p.get("run_id")==self.pose_run
                and p.get("atlas_pose_generation")==self.pose_generation
                and p.get("stationary") is True)

    def _current_pose(self):
        """Only publish a live pose alongside fresh current-run evidence."""
        p=self.live.snapshot().get("pipeline",{})
        return self._pose_binding_current(p) and not p.get("frame_stale")

    def _tracking_pose_bound(self):
        if "import_scene" in self.completed:
            return self._pose_binding_current(self.live.snapshot().get("pipeline",{}))
        return self._current_pose()

    def saved_scenes(self):
        """List recent saved sessions that the browser is allowed to load."""
        # Only sessions created by this workflow are listed. Never accept an
        # arbitrary filesystem path from a browser.
        if not self.root.is_dir():
            return []
        result=[]
        candidates=[]
        # Upload staging directories are transient and not saved scenes.
        for folder in self.root.iterdir():
            try:
                if str(UUID(folder.name))!=folder.name or folder.is_symlink() or not folder.is_dir():
                    continue
                candidates.append((folder.stat().st_mtime, folder))
            except (ValueError, OSError):
                continue
        for _, folder in sorted(candidates, reverse=True)[:50]:
            try:
                meta=json.loads((folder/"session.json").read_text())
                if meta.get("schema")!="atlas-workflow/1":
                    continue
                result.append(dict(run=folder.name,completed=meta["completed"]))
            except (ValueError, OSError, KeyError):
                continue
        return result

    def _persist(self):
        """Store completed geometry stages for later reload."""
        self._json("session.json",dict(schema="atlas-workflow/1",camera=self.camera,
            scan_source=self.scan_source,
            completed=sorted(self.completed.intersection({"calibrate","scan","reconstruct","align","import_scene"}))))

    def status(self):
        """Build a bounded status snapshot with current physical evidence only."""
        with self.lock:
            logs=""
            if self.folder and (self.folder/"job.log").is_file():
                with (self.folder/"job.log").open("rb") as f:
                    f.seek(max(0,(self.folder/"job.log").stat().st_size-5000))
                    logs=f.read(5000).decode(errors="replace")
            p=self.live.snapshot().get("pipeline",{})
            pose_current=self._current_pose()
            active_track=bool(self.folder and self.stage=="track" and self.busy)
            raw_belief=self._read("belief.json") if active_track else None
            now_ns=time.perf_counter_ns()
            age_ms=(now_ns-raw_belief["time_ns"])/1e6 if raw_belief else None
            publication=dict(active_track=active_track,pose_current=pose_current,
                pose_bound=self._pose_binding_current(p),frame_stale=bool(p.get("frame_stale")),
                last_belief_frame=raw_belief.get("frame_id") if raw_belief else None,
                last_belief_age_ms=age_ms,
                last_candidate_count=len(raw_belief.get("candidates",[])) if raw_belief else 0)
            belief=raw_belief if pose_current and raw_belief and 0<=age_ms<=1000 else None
            publication["reason"]=("published" if belief else "no_active_tracking" if not active_track
                else "pose_not_current" if not pose_current else "no_worker_belief" if not raw_belief
                else "worker_belief_stale")
            if belief and belief.get("estimated_demo") and belief.get("candidates"):
                expires=belief.get("plan_valid_until_ns")
                if expires is not None and now_ns>expires:
                    belief=dict(belief,candidates=[],planning_reason="Advisory proposal expired")
                    publication["reason"]="proposal_expired"
            scan_count=len(list((self.folder/"scan").glob("keyframe_*.png"))) if self.folder else 0
            scan_selection=None
            if self.folder and self.scan_source=='video' and 'scan' in self.completed:
                manifest=self._read('scan/scan.json') or {}
                scan_selection=manifest.get('selection')
            scan_live_revision=None
            if self.folder and self.stage=="scan" and self.busy:
                try:
                    scan_live_revision=str((self.folder/"scan"/"live.jpg").stat().st_mtime_ns)
                except FileNotFoundError:
                    pass
            cloud_revision=None
            if self.folder:
                try:
                    stat=(self.folder/"cloud.json").stat()
                    cloud_revision=f"{stat.st_mtime_ns}:{stat.st_size}:{stat.st_ino}"
                except FileNotFoundError:
                    pass
            return dict(run=self.folder.name if self.folder else None,stage=self.stage,
                        status=self.result,busy=self.busy,error=self.error,log=logs,
                        completed=sorted(self.completed),camera=self.camera,scan_count=scan_count,
                        scan_live_revision=scan_live_revision,scan_source=self.scan_source,scan_selection=scan_selection,
                        pipeline_status=p.get("status","off"),pipeline_run_id=p.get("run_id"),pose_current=pose_current,
                        manual_recovery=p.get("manual_recovery"),
                        camera_owner=self.stage if self.busy and (self.stage=="calibrate" or (self.stage=="scan" and self.scan_source!="video"))
                        else "peekabot" if self.live.alive else None,
                        runtime=self._runtime(p),
                        saved=self.saved_scenes(),
                        preview=bool(self.folder and (self.folder/"preview.jpg").is_file()),
                        cloud=cloud_revision is not None,cloud_revision=cloud_revision,
                        pose=self._read("pose.json") if self.folder and pose_current else None,
                        belief=belief,publication=publication,feet_proxy=p.get("atlas_feet_proxy",False))

    def belief_log(self, run):
        """Download the latest local belief episode; never accept a path."""
        with self.lock:
            if not self.folder or run != self.folder.name:
                raise ValueError("Scene changed")
            logs = sorted(self.folder.glob("beliefs-*.jsonl"), key=lambda p:p.stat().st_mtime_ns)
            if not logs:
                raise ValueError("No spatial belief log yet")
            path = logs[-1]
            with path.open("rb") as f:
                content = f.read(32*1024*1024+1)
            if len(content)>32*1024*1024:
                raise ValueError("Belief log exceeds 32 MiB; use the local file")
            return path.name, content[:content.rfind(b"\n")+1]

    def diagnostic_bundle(self, run, output=None):
        """Disk-backed HTTP export; in-memory output retained for small callers."""
        import io
        from .trial_archive import diagnostics
        with self.lock:
            if not self.folder or run != self.folder.name:
                raise ValueError("Scene changed")
            folder=self.folder
        data=io.BytesIO() if output is None else output
        diagnostics(data,folder,run)
        return "peekabot-diagnostics-"+run+".zip",data.getvalue() if output is None else output

    def asset(self,name):
        """Resolve an active-scene artifact to an allowlisted local file."""
        with self.lock:
            if not self.folder:
                raise ValueError("Create a scene session first")
            if name=="scan_live":
                path=self.folder/"scan"/"live.jpg"
                if self.stage!="scan" or not self.busy or not path.is_file():
                    raise ValueError("Live scan preview unavailable")
                return path
            if name=="scan":
                files=sorted((self.folder/"scan").glob("keyframe_*.png"))
                if not files:
                    raise ValueError("No scan frames yet")
                return files[-1]
            paths={"preview":"preview.jpg","cloud":"cloud.json","ply":"room.ply"}
            if name not in paths or not (self.folder/paths[name]).is_file():
                raise ValueError("Artifact unavailable")
            return self.folder/paths[name]

    def _launch(self,stage,commands):
        """Start an exclusive job and publish its outcome after cleanup."""
        self.stage,self.result,self.error=stage,"running",None
        self.cancel=False
        folder=self.folder
        def run():
            """Own child processes and retain diagnostics for the current job."""
            error=None
            try:
                with (folder/"job.log").open("wb") as log:
                    for cmd in commands:
                        with self.lock:
                            if self.cancel:
                                break
                            self.process=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL,env=dict(os.environ,PYTHONUNBUFFERED="1"))
                            proc=self.process
                        # Track worker must stop when its real pose/session is invalid.
                        while proc.poll() is None:
                            time.sleep(.2)
                            with self.lock:
                                if self.cancel or (stage=="track" and not self._tracking_pose_bound()):
                                    self.cancel=True
                                    proc.terminate()
                                    break
                        try:
                            code=proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            code=proc.wait()
                        if code and not self.cancel:
                            raise RuntimeError(f"{stage} exited with code {code}; inspect log")
            except Exception as exc:
                error=str(exc)
            finally:
                with self.lock:
                    self.process=None
                    self.error=error
                    self.result="error" if error else ("stopped" if self.cancel else "done")
                    if not error and not self.cancel and stage not in ("refresh_preview","demo_grid"):
                        self.completed.add(stage)
                        if stage in ("calibrate","scan","reconstruct","align"):
                            try:
                                self._persist()
                            except OSError as exc:
                                self.error=str(exc)
                                self.result="error"
                    if stage=="track":
                        try:
                            self.live.atlas_set_proxy(self.pose_run,self.pose_generation,False)
                        except (ValueError,AttributeError):
                            pass
        self.thread=Thread(target=run,daemon=True,name="atlas-workflow")
        self.thread.start()

    def close(self):
        """Cancel the active job and allow its subprocess to exit."""
        with self.lock:
            self.cancel=True
            thread=self.thread
        if thread and thread.is_alive():
            thread.join(timeout=7)

    def validate_scene_import(self, run):
        """Reject a changed scene or active camera/job before and after staging."""
        with self.lock:
            if run != (self.folder.name if self.folder else ""):
                raise ValueError("Scene changed; retry import")
            if self.busy or self.live.alive:
                raise ValueError("Stop live camera and other jobs before importing")

    def adopt_scene_import(self, run, staged):
        """Publish a fully prepared server-owned staging directory atomically."""
        with self.lock:
            self.validate_scene_import(run)
            staged = Path(staged)
            destination = self.root / str(uuid4())
            meta = dict(schema="atlas-workflow/1", camera=0, scan_source="external",
                        completed=["import_scene"])
            (staged/"session.json").write_text(json.dumps(meta, allow_nan=False))
            staged.rename(destination)
            self.folder = destination
            self.camera = 0
            self.scan_source = "external"
            self.completed = {"import_scene"}
            self.pose_run = self.pose_generation = None
            self.stage, self.result, self.error = "idle", "loaded", None
            return self.status()

    def validate_video_import(self, run):
        """Check the upload's scene token and the same exclusion gates as scanning."""
        with self.lock:
            if not self.folder or run != self.folder.name:
                raise ValueError("Scene changed; select or create a scene and retry")
            if self.busy or self.live.alive:
                raise ValueError("Stop live camera and other jobs before importing")
            if "scan" in self.completed or "import_scene" in self.completed:
                raise ValueError("Scene already has geometry; create a new scene")
            self._interpreter("atlas")

    def import_video(self, run, path, keyframes):
        """Adopt only a server-staged file, never a path from a JSON action."""
        with self.lock:
            self.validate_video_import(run)
            if type(keyframes) is not int or not 3 <= keyframes <= 24:
                raise ValueError("Choose 3–24 keyframes")
            path = Path(path)
            if path.suffix.lower() not in (".mov", ".mp4", ".m4v", ".avi") or not path.is_file():
                raise ValueError("Unsupported or missing video")
            # Distinct provenance from the live webcam and its calibration.
            ident = str(uuid4())
            inputs = self.folder / "imported-videos"
            inputs.mkdir(exist_ok=True)
            saved = inputs / (ident + path.suffix.lower())
            path.rename(saved)
            if (self.folder/"scan").exists():
                archive = self.folder/"partial-scans"
                archive.mkdir(exist_ok=True)
                (self.folder/"scan").rename(archive/str(uuid4()))
            self.scan_source = "video"
            self._persist()
            self._launch("scan", [[self._interpreter("atlas"), "-m", "atlas.perception.video_scan",
                "--video", str(saved), "--camera-key", "video:"+ident,
                "--output", str(self.folder/"scan"), "--max-keyframes", str(keyframes),
                "--static-room", "--dashboard-preview"]])
            return self.status()

    def action(self,body):
        """Validate and apply one operator action against the current scene."""
        with self.lock:
            task=body.get("task")
            if task=="stop":
                self.cancel=True
                return self.status()
            if task=="manual_cancel":
                self.live.cancel_manual_recovery(body.get("run_id"),body.get("epoch"),body.get("recovery_id"))
                return self.status()
            if task=="manual_depart":
                state=self.status()
                belief=state.get("belief") or {}
                candidates=belief.get("candidates") or []
                if ("import_scene" not in self.completed or not state.get("pose_current") or not self.busy
                        or self.stage!="track" or body.get("scene_run")!=state["run"]
                        or belief.get("status")!="PREDICTED" or not candidates
                        or candidates[0]!=body.get("candidate") or candidates[0].get("score",0)<=0):
                    raise ValueError("Recovery proposal changed; review the current route and retry")
                self.live.begin_manual_recovery(body.get("run_id"),body.get("epoch"),state["run"],
                    belief["map_id"],belief["planning_grid_id"],candidates[0])
                return self.status()
            if task=="proxy":
                if not self._current_pose() or self.stage!="track" or not self.busy:
                    raise ValueError("Start localized tracking first")
                if type(body.get("enabled")) is not bool:
                    raise ValueError("Proxy must be explicitly enabled/disabled")
                self.live.atlas_set_proxy(self.pose_run,self.pose_generation,body["enabled"])
                return self.status()
            if task in ("plan", "simulate"):
                if "import_scene" in self.completed:
                    raise ValueError("Estimated demo viewpoints are advisory; do not simulate physical arrival")
                if self.stage!="track" or not self.busy or not self._current_pose():
                    raise ValueError("Start localized tracking first")
                if task == "plan":
                    xy = body.get("robot_xy")
                    yaw = float(body.get("robot_yaw", 0.))
                    if xy is not None:
                        if not isinstance(xy, list) or len(xy) != 2:
                            raise ValueError("Finite simulated robot XY required")
                        xy = [float(value) for value in xy]
                    if not all(math.isfinite(value) for value in [yaw, *(xy or [])]):
                        raise ValueError("Finite simulated robot XY and yaw required")
                    self._json("plan.json", dict(live_run=self.pose_run, revision=str(uuid4()),
                                                robot_xy=xy, robot_yaw=yaw))
                else:
                    belief = self._read("belief.json") or {}
                    plan_time = belief.get("plan_time_ns")
                    now_ns = time.perf_counter_ns()
                    robot = belief.get("simulated_robot") or {}
                    settings = self._read("plan.json") or {}
                    current = settings.get("execution")
                    if current and (robot.get("execution_id") != current["id"] or robot["state"] != "arrived"):
                        raise ValueError("Recovery simulation is already running")
                    if (settings.get("revision") != belief.get("robot_settings_revision") or
                            plan_time is None or not 0 <= (now_ns - plan_time) / 1e9 <= 0.65 or
                            not belief.get("candidates") or not robot):
                        raise ValueError("Wait for a fresh reachable recovery viewpoint")
                    candidate = belief["candidates"][0]
                    deadline = belief.get("search_deadline_ns")
                    arrival = candidate.get("arrival_s")
                    score = candidate.get("score")
                    if (type(deadline) is not int or type(arrival) not in (int, float) or
                            type(score) not in (int, float) or not math.isfinite(arrival) or
                            not math.isfinite(score) or arrival < 0 or score <= 0 or
                            now_ns + arrival * 1e9 > deadline):
                        raise ValueError("Recovery candidate cannot arrive before search deadline")
                    self._json("plan.json", dict(live_run=self.pose_run, revision=str(uuid4()), robot_xy=robot["xy"],
                        robot_yaw=robot["yaw_rad"], execution=dict(id=str(uuid4()), started_ns=now_ns,
                        candidate=candidate)))
                return self.status()
            if self.busy:
                raise ValueError("A workflow job already owns resources")
            if task=="new":
                if self.live.alive:
                    raise ValueError("Stop live camera before creating scene")
                self.folder=self.root/str(uuid4())
                self.folder.mkdir(parents=True)
                self.camera=0
                self.scan_source="webcam"
                self.completed.clear()
                self.pose_run=self.pose_generation=None
                self.stage,self.result,self.error="idle","idle",None
                self._persist()
                return self.status()
            if task=="load":
                if self.live.alive:
                    raise ValueError("Stop live camera before loading a scene")
                run=body["run"]
                if not isinstance(run,str) or str(UUID(run))!=run:
                    raise ValueError("Invalid saved scene ID")
                if run not in {s["run"] for s in self.saved_scenes()}:
                    raise ValueError("Saved scene unavailable")
                folder=self.root/run
                meta=json.loads((folder/"session.json").read_text())
                required={"calibrate":["calibration.json"],"scan":["scan/scan.json"],
                          "reconstruct":["raw.npz","cloud.json"],
                          "align":["metric.npz","voxels.npz","survey.json","room.ply"],
                          "import_scene":["scene_external.npz","voxels_demo.npz","cloud.json"]}
                completed=set(meta["completed"])
                if not completed.issubset(required) or any(
                    not (folder/file).is_file() for stage in completed for file in required[stage]):
                    raise ValueError("Saved scene artifacts missing")
                if "import_scene" in completed:
                    from .external_scene import ensure_display_geometry
                    ensure_display_geometry(folder)
                self.folder=folder
                self.camera=int(meta["camera"])
                self.scan_source=meta.get("scan_source","webcam")
                self.completed=completed
                self.pose_run=self.pose_generation=None
                self.stage,self.result,self.error="idle","loaded",None
                return self.status()
            if not self.folder:
                raise ValueError("Create a scene session first")
            if task=="demo_grid":
                if "import_scene" not in self.completed or body.get("scene_run") != self.folder.name:
                    raise ValueError("Import the current estimated scene first")
                if self.live.alive:
                    raise ValueError("Stop the camera before preparing the planning map")
                self._launch(task, [[self._interpreter("atlas"),self.worker,task,str(self.folder)]])
                return self.status()
            if task=="demo_track":
                if "import_scene" not in self.completed:
                    raise ValueError("Import an estimated demo scene first")
                if body.get("scene_run") != self.folder.name:
                    raise ValueError("Scene changed; place camera again")
                height=body.get("target_height_cm",184)
                if type(height) not in (int,float) or not math.isfinite(height) or not 120<=height<=230:
                    raise ValueError("Target height must be 120–230 cm")
                if type(body.get("feet_proxy",True)) is not bool:
                    raise ValueError("Invalid optional full-box measurement setting")
                state = self.live.snapshot()
                p = state.get("pipeline", {})
                if (body.get("run_id") != p.get("run_id") or body.get("epoch") != state.get("epoch")
                        or not p.get("reference_token")):
                    raise ValueError("Select a target in the current camera run first")
                recovery=p.get("manual_recovery") or {}
                arriving=recovery.get("phase")=="moving"
                if body.get("recovery_id") is not None and not arriving:
                    raise ValueError("Recovery episode is no longer moving")
                if arriving and (body.get("recovery_id")!=recovery["id"] or recovery["scene_run"]!=self.folder.name
                        or recovery["map_id"]!=body.get("map_id") or recovery["grid_id"]!=body.get("grid_id")):
                    raise ValueError("Recovery episode or map changed; confirm the actual pose again")
                _, run, camera, generation = self.live.atlas_localization_frame(allow_moving=arriving)
                # Use the exact analyzed frame dimensions, not the raw preview.
                from .demo_pose import build_demo_pose
                import numpy as np
                cloud = self._read("cloud.json")
                if body.get("map_id") != cloud.get("map_id"):
                    raise ValueError("Map changed; place camera again")
                if not cloud.get("planning_grid") or body.get("grid_id") != cloud["planning_grid"].get("grid_id"):
                    raise ValueError("Prepare the current Atlas planning map first")
                with np.load(self.folder/"voxels_demo.npz", allow_pickle=False) as v:
                    if str(v["map_id"].item()) != cloud["map_id"]:
                        raise ValueError("Imported map identity mismatch")
                    pose = build_demo_pose(map_id=cloud["map_id"],run_id=run,
                        image_size=p["image_size"],placement=body["placement"],
                        origin=v["origin"],shape=v["state"].shape,resolution=float(v["resolution"]))
                grid = cloud["planning_grid"]
                ix,iy = (math.floor((pose["placement"][k]-grid["origin"][i])/grid["resolution"])
                         for i,k in enumerate(("x","y")))
                if not (0<=ix<grid["shape"][0] and 0<=iy<grid["shape"][1]):
                    raise ValueError("Place the camera inside the map")
                pose["target_height_m"]=height/100
                width=body.get("target_width_cm",45)
                if type(width) not in (int,float) or not math.isfinite(width) or not 25<=width<=80:
                    raise ValueError("Target apparent width must be 25–80 cm")
                pose["target_width_m"]=width/100
                walk=body.get("walking_start_xy")
                if walk is None:
                    walk=[pose["placement"]["x"],pose["placement"]["y"]]
                else:
                    if not isinstance(walk,list) or len(walk)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) for x in walk):
                        raise ValueError("Invalid walking start")
                    wx,wy=(math.floor((walk[i]-grid["origin"][i])/grid["resolution"]) for i in range(2))
                    if not (0<=wx<grid["shape"][0] and 0<=wy<grid["shape"][1] and grid["rows"][wx][wy]=="3"):
                        raise ValueError("Walking start must be a clear planning cell")
                pose["walking_start_xy"]=walk
                interpreter=self._interpreter("atlas")
                self.pose_run,self.pose_generation=run,generation
                self._json("pose.json",pose)
                self.completed.add("localize")
                (self.folder/"belief.json").unlink(missing_ok=True)
                (self.folder/"world-checkpoint.json").unlink(missing_ok=True)
                self._json("plan.json",dict(live_run=run,revision=str(uuid4()),
                    robot_xy=walk,
                    robot_yaw=math.radians(pose["placement"]["yaw_deg"])))
                if arriving:
                    self.live.confirm_manual_arrival(run,state["epoch"],recovery["id"],pose)
                self.live.atlas_set_proxy(run,generation,body.get("feet_proxy",True),height_assisted=False)
                self._launch("track",[[interpreter,self.worker,"track",str(self.folder),
                    "--episode",str(self.live.log.path.resolve()),"--episode-id",self.live.log.episode_id]])
                return self.status()
            if "import_scene" in self.completed:
                raise ValueError("External demo scene is read-only in the surveyed workflow; use demo_track with an assumed pose")
            f=str(self.folder)
            if task in ("calibrate","scan","reconstruct","align","refresh_preview") and self.live.alive:
                raise ValueError("Stop Peekabot camera before this stage")
            rerun = task == "reconstruct" and body.get("rerun") is True and "align" not in self.completed
            if task in self.completed and task not in ("localize","track") and not rerun:
                raise ValueError("Stage already complete; start a new scene to replace it")
            if task=="calibrate":
                camera=int(body.get("camera",self.camera))
                if not 0<=camera<=20:
                    raise ValueError("Camera index out of range")
                if "scan" in self.completed and self.scan_source!="video" and camera != self.camera:
                    raise ValueError("Use the camera that captured this scan or create a new scene")
                columns=int(body.get("columns",9)); rows=int(body.get("rows",6))
                square=float(body["square_m"])
                self.camera=camera
                self._launch(task,[[sys.executable,self.worker,task,f,"--camera",str(camera),
                    "--columns",str(columns),"--rows",str(rows),"--square",str(square)]])
            elif task=="scan":
                calibrated = "calibrate" in self.completed
                if not calibrated and body.get("preview") is not True:
                    raise ValueError("Calibrate the camera or request an unvalidated preview")
                if body.get("static_room") is not True:
                    raise ValueError("Confirm that the room is empty of moving people")
                camera = int(body.get("camera", self.camera))
                if not 0 <= camera <= 20:
                    raise ValueError("Camera index out of range")
                if calibrated and camera != self.camera:
                    raise ValueError("Use the calibrated camera or create a new scene")
                count=int(body.get("keyframes",12))
                if not 3<=count<=24:
                    raise ValueError("Choose 3–24 keyframes")
                command = [self._interpreter("atlas"), "-m", "atlas.perception.capture",
                           "--camera", str(camera), "--camera-key", f"webcam:{camera}",
                           "--output", str(self.folder/"scan"), "--max-keyframes", str(count), "--static-room", "--dashboard-preview"]
                if calibrated:
                    command.extend(["--calibration", str(self.folder/"calibration.json")])
                if (self.folder/"scan").exists():
                    archive = self.folder/"partial-scans"
                    archive.mkdir(exist_ok=True)
                    (self.folder/"scan").rename(archive/str(uuid4()))
                self.camera = camera
                self.scan_source = "webcam"
                self._persist()
                self._launch(task, [command])
            elif task=="reconstruct":
                if "scan" not in self.completed:
                    raise ValueError("Complete a valid static scan first")
                device=body.get("device","auto")
                if device not in ("auto","cpu","mps","cuda"):
                    raise ValueError("Invalid inference device")
                max_views=body.get("max_views")
                if max_views is not None and (type(max_views) is not int or not 3<=max_views<=24):
                    raise ValueError("Reconstruction view limit must be 3–24")
                if (self.folder/"raw.npz").exists() and not rerun:
                    # A prior preview failure must not require repeating inference.
                    self._launch(task,[[self._interpreter("atlas"),self.worker,"preview",f]])
                else:
                    interpreter, source, model, revision = self._reconstruction_config()
                    atlas_python = self._interpreter("atlas")
                    if rerun:
                        archive = self.folder/"reconstruction-attempts"/str(uuid4())
                        archive.mkdir(parents=True)
                        for name in ("raw.npz", "cloud.json", "metric.npz", "voxels.npz", "room.ply",
                                     "anchors.json", "job.log"):
                            path = self.folder/name
                            if path.is_file():
                                path.rename(archive/name)
                        self.completed.discard("reconstruct")
                        self._persist()
                    command=[interpreter,"-m","atlas.perception.reconstruct","mapanything",
                        "--scan",str(self.folder/"scan"),"--source",str(source),"--revision",revision,
                        "--model-dir",str(model),"--device",device,"--output",str(self.folder/"raw.npz")]
                    if max_views is not None:
                        command.extend(["--max-views",str(max_views)])
                    self._launch(task,[command,[atlas_python,self.worker,"preview",f]])
            elif task=="refresh_preview":
                if "reconstruct" not in self.completed or not (self.folder/"raw.npz").is_file():
                    raise ValueError("Complete reconstruction before refreshing preview")
                command=[self._interpreter("atlas"),self.worker,"preview",f]
                if "align" not in self.completed:
                    command.append("--raw-preview")
                self._launch(task,[command])
            elif task=="align":
                if "reconstruct" not in self.completed:
                    raise ValueError("Reconstruct first")
                survey=body["survey"]
                if not isinstance(survey,dict):
                    raise ValueError("Survey required")
                self._json("survey.json",survey)
                bounds=body["bounds"]
                self._json("bounds.json",bounds)
                # Retry a failed grid/preview using the unchanged raw reconstruction.
                for name in ("metric.npz","voxels.npz","room.ply","anchors.json"):
                    (self.folder/name).unlink(missing_ok=True)
                self._launch(task,[[self._interpreter("atlas"),self.worker,task,f]])
            elif task=="localize":
                if "align" not in self.completed:
                    raise ValueError("Validate metric map first")
                if "calibrate" not in self.completed:
                    raise ValueError("Measure webcam intrinsics before physical localization")
                frame,run,camera,generation=self.live.atlas_localization_frame()
                if camera!=self.camera:
                    raise ValueError("Webcam differs from calibrated camera")
                self.pose_run,self.pose_generation=run,generation
                self.completed.discard("localize")
                (self.folder/"pose.json").unlink(missing_ok=True)
                (self.folder/"localization.jpg").write_bytes(frame)
                self._json("noise.json",body["noise"])
                self._launch(task,[[self._interpreter("atlas"),self.worker,task,f,
                    "--run-id",run,"--camera",str(camera)]])
            elif task=="track":
                if not self._current_pose():
                    raise ValueError("Localize this current stationary physical webcam first")
                (self.folder/"belief.json").unlink(missing_ok=True)
                settings = self._read("plan.json") or {}
                if settings.get("live_run") != self.pose_run:
                    self._json("plan.json", dict(live_run=self.pose_run, revision=str(uuid4()),
                                                robot_xy=None, robot_yaw=0.))
                self.live.atlas_set_proxy(self.pose_run,self.pose_generation,False)
                self._launch(task,[[self._interpreter("atlas"),self.worker,task,f,
                    "--episode",str(self.live.log.path.resolve()),"--episode-id",self.live.log.episode_id]])
            else:
                raise ValueError("Unknown workflow task")
            return self.status()
