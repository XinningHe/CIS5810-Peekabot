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
    def __init__(self, live, root="active_perception_runs"):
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
        self.completed=set()
        self.worker=str(Path(__file__).with_name("atlas_worker.py").resolve())

    @property
    def busy(self):
        return bool(self.thread and self.thread.is_alive())

    @property
    def blocks_pipeline(self):
        with self.lock:
            return self.busy and self.stage in ("calibrate","scan","reconstruct","align")

    def _json(self,name,value):
        path=self.folder/name
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value,allow_nan=False))
        tmp.replace(path)

    def _read(self,name):
        path=self.folder/name
        return json.loads(path.read_text()) if path.is_file() else None

    def _interpreter(self, kind):
        default=Path.cwd().parent/("Robotics/Atlas/.venv/bin/python" if kind=="atlas" else "map-anything/.venv/bin/python")
        path=Path(os.environ.get("ATLAS_PYTHON" if kind=="atlas" else "MAPANYTHING_PYTHON",str(default))).expanduser().absolute()
        if not path.is_file():
            raise ValueError(f"Missing {kind} interpreter: {path}; configure environment")
        return str(path)

    def _current_pose(self):
        if self.pose_run is None or "localize" not in self.completed:
            return False
        p=self.live.snapshot().get("pipeline",{})
        return (p.get("status")=="running" and not p.get("frame_stale")
                and p.get("run_id")==self.pose_run
                and p.get("atlas_pose_generation")==self.pose_generation
                and p.get("stationary") is True)

    def saved_scenes(self):
        # Only sessions created by this workflow are listed. Never accept an
        # arbitrary filesystem path from a browser.
        if not self.root.is_dir():
            return []
        result=[]
        for folder in sorted(self.root.iterdir(),key=lambda p:p.stat().st_mtime,reverse=True)[:50]:
            if not folder.is_dir() or folder.is_symlink():
                continue
            try:
                if str(UUID(folder.name))!=folder.name:
                    continue
                meta=json.loads((folder/"session.json").read_text())
                if meta.get("schema")!="atlas-workflow/1":
                    continue
                result.append(dict(run=folder.name,completed=meta["completed"]))
            except (ValueError, OSError, KeyError):
                continue
        return result

    def _persist(self):
        self._json("session.json",dict(schema="atlas-workflow/1",camera=self.camera,
            completed=sorted(self.completed.intersection({"calibrate","scan","reconstruct","align"}))))

    def status(self):
        with self.lock:
            logs=""
            if self.folder and (self.folder/"job.log").is_file():
                with (self.folder/"job.log").open("rb") as f:
                    f.seek(max(0,(self.folder/"job.log").stat().st_size-5000))
                    logs=f.read(5000).decode(errors="replace")
            p=self.live.snapshot().get("pipeline",{})
            pose_current=self._current_pose()
            belief=self._read("belief.json") if self.folder and self.stage=="track" and self.busy and pose_current else None
            if belief and not 0 <= (time.perf_counter_ns()-belief["time_ns"])/1e9 <= 1.:
                belief=None
            scan_count=len(list((self.folder/"scan").glob("keyframe_*.png"))) if self.folder else 0
            return dict(run=self.folder.name if self.folder else None,stage=self.stage,
                        status=self.result,busy=self.busy,error=self.error,log=logs,
                        completed=sorted(self.completed),camera=self.camera,scan_count=scan_count,
                        pipeline_status=p.get("status","off"),pose_current=pose_current,
                        saved=self.saved_scenes(),
                        preview=bool(self.folder and (self.folder/"preview.jpg").is_file()),
                        cloud=bool(self.folder and (self.folder/"cloud.json").is_file()),
                        pose=self._read("pose.json") if self.folder and pose_current else None,
                        belief=belief,feet_proxy=p.get("atlas_feet_proxy",False))

    def asset(self,name):
        with self.lock:
            if not self.folder:
                raise ValueError("Create a scene session first")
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
        self.stage,self.result,self.error=stage,"running",None
        self.cancel=False
        folder=self.folder
        def run():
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
                                if self.cancel or (stage=="track" and not self._current_pose()):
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
                    if not error and not self.cancel:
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
        with self.lock:
            self.cancel=True
            thread=self.thread
        if thread and thread.is_alive():
            thread.join(timeout=7)

    def action(self,body):
        with self.lock:
            task=body.get("task")
            if task=="stop":
                self.cancel=True
                return self.status()
            if task=="proxy":
                if not self._current_pose() or self.stage!="track" or not self.busy:
                    raise ValueError("Start localized tracking first")
                if type(body.get("enabled")) is not bool:
                    raise ValueError("Proxy must be explicitly enabled/disabled")
                self.live.atlas_set_proxy(self.pose_run,self.pose_generation,body["enabled"])
                return self.status()
            if task=="plan":
                if self.stage!="track" or not self.busy or not self._current_pose():
                    raise ValueError("Start localized tracking first")
                xy=body.get("robot_xy")
                yaw=float(body.get("robot_yaw",0.))
                if xy is not None and (len(xy)!=2 or not all(math.isfinite(float(x)) for x in xy)):
                    raise ValueError("Finite simulated robot XY required")
                if not math.isfinite(yaw):
                    raise ValueError("Finite robot yaw required")
                self._json("plan.json",dict(robot_xy=xy,robot_yaw=yaw))
                return self.status()
            if self.busy:
                raise ValueError("A workflow job already owns resources")
            if task=="new":
                if self.live.alive:
                    raise ValueError("Stop live camera before creating scene")
                self.folder=self.root/str(uuid4())
                self.folder.mkdir(parents=True)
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
                          "align":["metric.npz","voxels.npz","survey.json","room.ply"]}
                completed=set(meta["completed"])
                if not completed.issubset(required) or any(
                    not (folder/file).is_file() for stage in completed for file in required[stage]):
                    raise ValueError("Saved scene artifacts missing")
                self.folder=folder
                self.camera=int(meta["camera"])
                self.completed=completed
                self.pose_run=self.pose_generation=None
                self.stage,self.result,self.error="idle","loaded",None
                return self.status()
            if not self.folder:
                raise ValueError("Create a scene session first")
            f=str(self.folder)
            if task in ("calibrate","scan","reconstruct","align") and self.live.alive:
                raise ValueError("Stop Peekabot camera before this stage")
            if task in self.completed and task not in ("localize","track"):
                raise ValueError("Stage already complete; start a new scene to replace it")
            if task=="calibrate":
                self.camera=int(body.get("camera",0))
                if not 0<=self.camera<=20:
                    raise ValueError("Camera index out of range")
                columns=int(body.get("columns",9)); rows=int(body.get("rows",6))
                square=float(body["square_m"])
                self._launch(task,[[sys.executable,self.worker,task,f,"--camera",str(self.camera),
                    "--columns",str(columns),"--rows",str(rows),"--square",str(square)]])
            elif task=="scan":
                if "calibrate" not in self.completed or body.get("static_room") is not True:
                    raise ValueError("Calibrate and explicitly confirm empty static room")
                count=int(body.get("keyframes",12))
                if not 3<=count<=24:
                    raise ValueError("Choose 3–24 keyframes")
                if (self.folder/"scan").exists():
                    raise ValueError("Previous scan retained; create a new scene to retry")
                self._launch(task,[[self._interpreter("atlas"),"-m","atlas.perception.capture",
                    "--camera",str(self.camera),"--camera-key",f"webcam:{self.camera}",
                    "--calibration",str(self.folder/"calibration.json"),
                    "--output",str(self.folder/"scan"),"--max-keyframes",str(count),"--static-room"]])
            elif task=="reconstruct":
                if "scan" not in self.completed:
                    raise ValueError("Complete a valid static scan first")
                source=Path(os.environ.get("MAPANYTHING_SOURCE",str(Path.cwd().parent/"map-anything"))).expanduser().resolve()
                model=Path(os.environ.get("MAPANYTHING_MODEL",str(source/"checkpoints/map-anything-apache"))).expanduser().resolve()
                revision=os.environ.get("MAPANYTHING_REVISION")
                if not revision or not source.is_dir() or not model.is_dir():
                    raise ValueError("Set MAPANYTHING_SOURCE, MAPANYTHING_MODEL and MAPANYTHING_REVISION before launch")
                device=body.get("device","auto")
                if device not in ("auto","cpu","mps","cuda"):
                    raise ValueError("Invalid inference device")
                if (self.folder/"raw.npz").exists():
                    # A prior preview failure must not require repeating inference.
                    self._launch(task,[[self._interpreter("atlas"),self.worker,"preview",f]])
                else:
                    self._launch(task,[[self._interpreter("map"),"-m","atlas.perception.reconstruct","mapanything",
                        "--scan",str(self.folder/"scan"),"--source",str(source),"--revision",revision,
                        "--model-dir",str(model),"--device",device,"--output",str(self.folder/"raw.npz")],
                        [self._interpreter("atlas"),self.worker,"preview",f]])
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
                self._json("plan.json",dict(robot_xy=None,robot_yaw=0.))
                self.live.atlas_set_proxy(self.pose_run,self.pose_generation,False)
                self._launch(task,[[self._interpreter("atlas"),self.worker,task,f,
                    "--episode",str(self.live.log.path.resolve())]])
            else:
                raise ValueError("Unknown workflow task")
            return self.status()
