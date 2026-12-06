"""Local subprocess entry points for the active-perception dashboard.

Run this file with the selected Python interpreter; Atlas is imported only for
scene operations. No synthetic camera, pose or reconstruction fallback.
"""
import argparse
from collections import deque
import json
from pathlib import Path
import time
import uuid
import numpy as np


def json_scalar(value):
    """Convert NumPy numeric scalars only; reject unexpected arrays/objects."""
    if isinstance(value, (np.integer, np.floating, np.bool_)):
        return value.item()
    raise TypeError(f"Unsupported Atlas JSON value: {type(value).__name__}")


def write_json(path, value):
    """Publish a complete JSON file in place for concurrent readers."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, allow_nan=False, default=json_scalar, indent=2))
    tmp.replace(path)


def calibrate(folder, camera, columns, rows, square):
    """Fit intrinsics from diverse views of a measured checkerboard."""
    import cv2
    folder = Path(folder)
    if not (4 <= columns <= 20 and 4 <= rows <= 20 and .005 <= square <= .2):
        raise ValueError("Invalid measured checkerboard dimensions")
    pattern = (columns, rows)
    obj = np.zeros((columns*rows, 3), np.float32)
    obj[:, :2] = np.mgrid[0:columns, 0:rows].T.reshape(-1, 2)*square
    cap = cv2.VideoCapture(camera)
    points, descriptions = [], []
    started = time.monotonic()
    last = 0.
    size = None
    try:
        if not cap.isOpened():
            raise RuntimeError("Cannot open calibration camera")
        while len(points) < 18 and time.monotonic()-started < 120:
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError("Camera read failed")
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            h,w = gray.shape
            if size is not None and size != (w,h):
                raise ValueError("Camera resolution changed")
            size = (w,h)
            found, corners = cv2.findChessboardCornersSB(gray, pattern)
            if found:
                xy = corners.reshape(-1,2)/[w,h]
                # Four normalized corner locations capture translation, scale,
                # roll and perspective diversity. This is a heuristic, not a
                # guarantee of well-conditioned calibration.
                d = xy[[0,columns-1,-columns,-1]].ravel()
                if (time.monotonic()-last > .65 and
                        all(np.linalg.norm(d-old)>.10 for old in descriptions)):
                    points.append(corners.astype(np.float32))
                    descriptions.append(d)
                    last = time.monotonic()
                    print("Calibration view",len(points),"/18",flush=True)
                cv2.drawChessboardCorners(frame,pattern,corners,found)
            if time.monotonic()-last > .1 or found:
                cv2.putText(frame,f"Views {len(points)}/18 - move and tilt board",
                            (15,35),cv2.FONT_HERSHEY_SIMPLEX,.65,(0,255,0),2)
                ok, data = cv2.imencode(".jpg",frame)
                if ok:
                    tmp=folder/"preview.tmp"
                    tmp.write_bytes(data.tobytes())
                    tmp.replace(folder/"preview.jpg")
        if len(points)<12:
            raise ValueError("Too few diverse checkerboard views; try again")
        rms,K,D,_,_ = cv2.calibrateCamera([obj]*len(points),points,size,None,None)
        if not np.isfinite(rms) or rms>1.5:
            raise ValueError(f"Calibration fit RMS too high: {rms:.3f}px")
        write_json(folder/"calibration.json",dict(schema="peekabot-intrinsics/1",
            camera_key=f"webcam:{camera}",calibration_id=str(uuid.uuid4()),
            width=size[0],height=size[1],K=K.tolist(),distortion=D.ravel().tolist(),
            distortion_model="opencv",fit_rms_px=float(rms),views=len(points),
            checkerboard=dict(columns=columns,rows=rows,square_m=square),
            validation="training reprojection only"))
    finally:
        cap.release()


def tag_centers(rgb):
    """Return unique marker centers and projected areas in image pixels."""
    import cv2
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    detector=cv2.aruco.ArucoDetector(dictionary)
    corners,ids,_=detector.detectMarkers(gray)
    found={}
    if ids is None:
        return found
    for ident,quad in zip(ids.ravel(),corners):
        q=quad.reshape(4,2).astype(np.float32)
        # Intersection of projected diagonals, not the arithmetic mean.
        H=cv2.getPerspectiveTransform(np.float32([[0,0],[1,0],[1,1],[0,1]]),q)
        uv=cv2.perspectiveTransform(np.float32([[[.5,.5]]]),H)[0,0]
        area=abs(cv2.contourArea(q))
        if int(ident) in found:
            raise ValueError("Duplicate marker ID in one image")
        found[int(ident)]=(uv,area)
    return found


def survey(path):
    """Load distinct fit and holdout tags in the measured world frame."""
    rows=json.loads(Path(path).read_text())
    fit,held=rows["fit"],rows["holdout"]
    if len(fit)<6 or len(held)<3 or len(fit)+len(held)>50:
        raise ValueError("Need >=6 fit and >=3 held-out surveyed tags")
    ids=[r["id"] for r in fit+held]
    if any(type(i) is not int or not 0<=i<50 for i in ids) or len(set(ids))!=len(ids):
        raise ValueError("Unique tag IDs 0–49 required")
    xyz=np.asarray([r["world_xyz_m"] for r in fit+held],float)
    if xyz.shape!=(len(ids),3) or not np.isfinite(xyz).all():
        raise ValueError("Measured tag coordinates required")
    if np.linalg.matrix_rank(xyz[:len(fit)]-xyz[:len(fit)].mean(0))<3:
        raise ValueError("Fit markers must span noncoplanar positions")
    if min(np.linalg.norm(xyz[i]-xyz[j]) for i in range(len(ids)) for j in range(i))<.03:
        raise ValueError("Surveyed marker centers must be distinct")
    return rows


def align_tags(folder):
    """Align reconstruction using measured tags and build voxel evidence."""
    from atlas.perception.scene import SceneBundle, align, export_ply
    from atlas.perception.grid import from_scene
    folder=Path(folder)
    rows=survey(folder/"survey.json")
    bundle=SceneBundle.load(folder/"raw.npz")
    best={}
    for view,rgb in enumerate(bundle.rgb):
        for ident,(uv,area) in tag_centers(rgb).items():
            u,v=map(int,np.rint(uv))
            if (0<=v<rgb.shape[0] and 0<=u<rgb.shape[1] and
                    bundle.valid[view,v,u] and area>best.get(ident,(0,None))[0]):
                best[ident]=(area,dict(view=view,u=u,v=v))
    anchors={}
    for group in ("fit","holdout"):
        missing=[r["id"] for r in rows[group] if r["id"] not in best]
        if missing:
            raise ValueError(f"Tags missing or invalid in reconstruction: {missing}")
        anchors[group]=[dict(best[r["id"]][1],world_xyz_m=r["world_xyz_m"]) for r in rows[group]]
    write_json(folder/"anchors.json",anchors)
    metric=align(bundle,anchors)
    metric.require_metric()
    metric.save(folder/"metric.npz")
    export_ply(metric,folder/"room.ply")
    bounds=json.loads((folder/"bounds.json").read_text())
    voxels=from_scene(metric,bounds["lower"],bounds["upper"],resolution=bounds["resolution"])
    voxels.save(folder/"voxels.npz")
    print(json.dumps(metric.meta["alignment"]),flush=True)


def localize_tags(folder, run_id, camera_index):
    """Estimate a physical pose from a frame of the calibrated stationary camera."""
    import cv2
    from atlas.perception.scene import SceneBundle
    from atlas.perception.capture import calibration
    from atlas.perception.localize import localize
    folder=Path(folder)
    rows=survey(folder/"survey.json")
    scene=SceneBundle.load(folder/"metric.npz").require_metric()
    c,K,D=calibration(folder/"calibration.json")
    if c["camera_key"]!=f"webcam:{camera_index}":
        raise ValueError("Physical camera differs from calibration")
    bgr=cv2.imread(str(folder/"localization.jpg"))
    if bgr is None or bgr.shape[:2]!=(c["height"],c["width"]):
        raise ValueError("Live camera resolution differs from calibration")
    detected=tag_centers(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB))
    groups={}
    for group in ("fit","holdout"):
        groups[group]=[dict(world_xyz_m=r["world_xyz_m"],uv=detected[r["id"]][0].tolist())
                       for r in rows[group] if r["id"] in detected]
    T,report=localize(K,D,groups["fit"],groups["holdout"])
    noise=json.loads((folder/"noise.json").read_text())
    sigmas=[float(noise[k]) for k in ("translation_sigma_m","rotation_sigma_rad","pixel_sigma")]
    if not np.isfinite(sigmas).all() or min(sigmas)<=0:
        raise ValueError("Positive experimental uncertainty settings required")
    write_json(folder/"pose.json",dict(map_id=scene.meta["map_id"],
        source_id=f"webcam:{run_id}",calibration_id=c["calibration_id"],
        image_size=[c["width"],c["height"]],K=K.tolist(),distortion=D.tolist(),
        T_WC=T.tolist(),pose_kind="surveyed_stationary_physical",
        pose_cov=np.diag([sigmas[0]**2]*3+[sigmas[1]**2]*3).tolist(),
        pixel_sigma=sigmas[2],localization=report,
        covariance_status="operator supplied; uncalibrated"))


def track(folder, episode, episode_id, robot_xy, robot_yaw):
    """Consume live frame evidence and publish the Atlas belief and simulation state."""
    from atlas.perception.scene import SceneBundle
    from atlas.perception.grid import VoxelMap
    from atlas.perception.evidence_runtime import EvidenceSession
    from atlas.perception.planner import SimulatedRecovery

    folder=Path(folder)
    camera = json.loads((folder/"pose.json").read_text())
    estimated = camera.get("pose_kind") == "operator_assumed_stationary"
    if estimated:
        from types import SimpleNamespace
        with np.load(folder/"scene_external.npz", allow_pickle=False) as data:
            scene = SimpleNamespace(meta=json.loads(str(data["meta"].item())))
        voxels = VoxelMap.load(folder/"voxels_demo.npz")
    else:
        scene = SceneBundle.load(folder/"metric.npz")
        voxels = VoxelMap.load(folder/"voxels.npz")
    plan_file=folder/"plan.json"
    initial_settings=json.loads(plan_file.read_text()) if plan_file.is_file() else dict(robot_xy=robot_xy,robot_yaw=robot_yaw)
    if estimated:
        robot_xy,robot_yaw=initial_settings.get("robot_xy"),initial_settings.get("robot_yaw",0.)
        if robot_xy is None:
            raise ValueError("Estimated demo requires the confirmed camera XY")
    runtime=EvidenceSession(scene, voxels, camera,
        mode="live",robot_xy=robot_xy,robot_yaw=robot_yaw,
        max_gap_s=30. if estimated else 5., prediction_horizon_s=1.5, estimated_demo=estimated)
    if estimated:
        display = json.loads((folder/"cloud.json").read_text()).get("planning_grid",{})
        if display.get("grid_id") != runtime.planning_grid_id:
            raise ValueError("Planning grid changed; rebuild the displayed map")
    trail=deque(maxlen=120)
    motion_diagnostics=None
    if estimated:
        from atlas.perception.motion_diagnostics import MotionDiagnostics
        motion_diagnostics=MotionDiagnostics()
    last_uid=None
    checkpoint_path = folder/"world-checkpoint.json"
    if not estimated and checkpoint_path.is_file():
        try:
            saved = json.loads(checkpoint_path.read_text())
            posterior = saved["posterior"]
            if posterior["episode_id"] == episode_id:
                runtime.restore_checkpoint(posterior)
                trail.extend(saved["observed_filter_trail"])
                last_uid = posterior["target_uid"]
        except (KeyError, ValueError, TypeError) as exc:
            print(f"Rejected saved live belief: {exc}", flush=True)

    settings = dict(robot_xy=robot_xy, robot_yaw=robot_yaw)
    motion = None
    candidates, plan_time_ns = [], None
    demo_plan = {}
    plan_file = folder/"plan.json"
    trial_id=str(uuid.uuid4())
    log=folder/("beliefs-"+trial_id+".jsonl")
    if estimated:
        import hashlib
        import sys
        import platform
        from atlas.perception import demo_search, search_belief, evidence_runtime, planner, grid, belief, geometry, demo_landmarks, motion_diagnostics as motion_module
        modules=(demo_search,search_belief,evidence_runtime,planner,grid,belief,geometry,demo_landmarks,motion_module)
        fingerprints={m.__name__:hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() for m in modules}
        fingerprints["peekabot.atlas_worker"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        write_json(folder/("trial-"+trial_id+".json"),dict(schema="peekabot-trial/1",
            trial_id=trial_id,episode_id=episode_id,created_utc_ns=time.time_ns(),
            start_monotonic_ns=time.perf_counter_ns(),camera=camera,initial_settings=initial_settings,
            map_id=voxels.map_id,planning_grid_id=runtime.planning_grid_id,
            voxel_shape=list(voxels.state.shape),voxel_counts={str(i):int((voxels.state==i).sum()) for i in (0,1,2)},
            python=sys.version,architecture=platform.machine(),source_sha256=fingerprints,
            policy=dict(short_horizon_s=runtime.prediction_horizon_s,search_expiry_s=runtime.max_gap_s,
                        filter_q=runtime.filter.q,target_max_speed=demo_search.TARGET_SPEED_M_S,
                        camera_speed=demo_search.SPEED_M_S,arrival_budget=demo_search.ARRIVAL_BUDGET_S,
                        search_model="recursive_cardinal_grid",negative_evidence_interval_ns=search_belief.EVIDENCE_INTERVAL_NS)))
    with open(episode) as f, log.open("x") as record:
        f.seek(0,2)
        while True:
            pos=f.tell()
            line=f.readline()
            if not line.endswith("\n"):
                f.seek(pos)
                time.sleep(.025)
                continue
            event = json.loads(line)
            if event.get("kind") != "atlas_frame":
                continue
            updated_settings = json.loads(plan_file.read_text()) if plan_file.is_file() else settings
            if updated_settings != settings:
                settings = updated_settings
                candidates, plan_time_ns = [], None
                demo_plan = {}
                execution = settings.get("execution")
                motion = (SimulatedRecovery(execution["candidate"]["path_xy"], settings["robot_yaw"],
                                            execution["candidate"]["yaw_rad"]) if execution else None)
            now_ns = time.perf_counter_ns()
            simulated_robot = None
            if motion is not None:
                execution = settings["execution"]
                simulated_robot = motion.pose_at((now_ns - execution["started_ns"]) / 1e9)
                simulated_robot.update(path_xy=execution["candidate"]["path_xy"], execution_id=execution["id"])
            elif settings.get("robot_xy") is not None:
                simulated_robot = dict(xy=settings["robot_xy"], yaw_rad=settings["robot_yaw"], state="ready")
            runtime.robot_xy = (simulated_robot["xy"] if simulated_robot and
                                simulated_robot["state"] != "moving" else None)
            runtime.robot_yaw = simulated_robot["yaw_rad"] if simulated_robot else 0.
            out=runtime.consume(event, now_ns=now_ns)
            consumed_ns=time.perf_counter_ns()
            if out is not None:
                if estimated:
                    out["debug"]=dict(out.get("debug",{}),trial_id=trial_id,
                        worker_consume_ms=(consumed_ns-now_ns)/1e6,
                        input_event=event,generated_candidates=len(out.get("candidates",[])),
                        generated_plan_time_ns=out.get("plan_time_ns"))
                if out["target_uid"]!=last_uid:
                    trail.clear()
                    checkpoint_path.unlink(missing_ok=True)
                    candidates, plan_time_ns = [], None
                    demo_plan = {}
                    last_uid=out["target_uid"]
                if out["measurement_accepted"] and out["belief"] is not None:
                    trail.append(dict(time_ns=out["time_ns"],xy=out["belief"]["mean"][:2]))
                    if not estimated:
                        write_json(checkpoint_path, dict(posterior=runtime.checkpoint(),
                                                        observed_filter_trail=list(trail)))
                if out["status"] != "PREDICTED":
                    candidates, plan_time_ns = [], None
                    demo_plan = {}
                elif out.get("plan_time_ns") is not None:
                    candidates, plan_time_ns = out["candidates"], out["plan_time_ns"]
                    demo_plan = {k:out[k] for k in ("occluder","planning_reason","plan_valid_until_ns")
                                 if k in out} if estimated else {}
                if plan_time_ns is not None:
                    deadline = out.get("search_deadline_ns", 0)
                    publish_ns = time.perf_counter_ns()
                    if estimated and "plan_valid_until_ns" in demo_plan:
                        # Advisory arrival budget is distinct from current evidence expiry.
                        valid = plan_time_ns <= publish_ns <= min(deadline,demo_plan["plan_valid_until_ns"])
                        candidates = [c for c in candidates if valid and c["score"]>0]
                        if not valid:
                            out["debug"]["publication_rejection"]="advisory_expired_before_publish"
                            demo_plan = {}
                            plan_time_ns = None
                    else:
                        candidates = [c for c in candidates
                                      if c["score"] > 0 and publish_ns + c["arrival_s"] * 1e9 <= deadline]
                        if not candidates or not 0 <= (publish_ns - plan_time_ns) / 1e9 <= 0.65:
                            candidates, plan_time_ns = [], None
                    if estimated:
                        out.update(demo_plan)
                out["candidates"], out["plan_time_ns"] = candidates, plan_time_ns
                out["simulated_robot"] = simulated_robot
                out["robot_settings_revision"] = settings.get("revision")
                out["observed_filter_trail"]=list(trail)
                if motion_diagnostics is not None:
                    out["motion_diagnostics"]=motion_diagnostics.update(out,runtime.belief,runtime.filter)
                if estimated:
                    out["debug"]["published_candidates"]=len(candidates)
                    out["debug"]["capture_to_publish_ms"]=(time.perf_counter_ns()-out["time_ns"])/1e6
                record.write(json.dumps(out,allow_nan=False,default=json_scalar,separators=(",",":"))+"\n")
                record.flush()
                # Full candidate evaluations and input evidence are disk-only.
                if estimated:
                    out.pop("planning_diagnostics",None)
                    out["debug"].pop("input_event",None)
                    out["debug"].pop("frame_observation",None)
                write_json(folder/"belief.json",out)


def preview(folder, raw_only=False):
    """Write bounded scene, camera-trajectory and occupancy data for the browser."""
    from atlas.perception.scene import SceneBundle
    from atlas.perception.grid import VoxelMap
    if __package__:
        from .atlas_preview import build_preview
    else:
        from atlas_preview import build_preview
    folder=Path(folder)
    metric = not raw_only and all((folder/name).is_file()
                                  for name in ("metric.npz", "voxels.npz", "room.ply"))
    b=SceneBundle.load(folder/("metric.npz" if metric else "raw.npz"))
    if metric:
        b.require_metric()
    data=build_preview(b)
    data.update(metric=metric, map_id=b.meta["map_id"])
    if metric:
        v=VoxelMap.load(folder/"voxels.npz")
        clear=v.ground_clearance(.45,.22)
        if clear.size<=100000:
            z0=int(np.floor((.12-v.origin[2])/v.resolution))
            z1=int(np.floor((.45-v.origin[2])/v.resolution))
            layer=v.state[:,:,z0:z1+1]
            occupancy=np.zeros(clear.shape,dtype=np.uint8)
            occupancy[(layer==1).all(axis=2)]=1
            occupancy[(layer==2).any(axis=2)]=2
            data["grid"]=dict(origin=v.origin[:2].tolist(),resolution=v.resolution,
                              clear=clear.astype(int).tolist(),occupancy=occupancy.tolist())
    write_json(folder/"cloud.json",data)


def demo_grid(folder):
    """Publish the exact grid used by Atlas, not a browser-derived surrogate."""
    from atlas.perception.grid import VoxelMap
    from atlas.perception.planner import planning_grid
    folder = Path(folder)
    voxels = VoxelMap.load(folder/"voxels_demo.npz")
    cloud = json.loads((folder/"cloud.json").read_text())
    if voxels.map_id != cloud.get("map_id") or cloud.get("demo") is not True:
        raise ValueError("Imported demo grid identity mismatch")
    cloud["planning_grid"] = planning_grid(voxels)
    if __package__:
        from .occupancy_display import occupancy_display
    else:
        from occupancy_display import occupancy_display
    cloud["occupancy_surface"] = occupancy_display(voxels, cloud["planning_grid"]["grid_id"])
    write_json(folder/"cloud.json",cloud)


def main():
    """Dispatch an isolated workstation subprocess command."""
    p=argparse.ArgumentParser()
    p.add_argument("task",choices=["calibrate","align","localize","track","preview","demo_grid"])
    p.add_argument("folder")
    p.add_argument("--camera",type=int,default=0)
    p.add_argument("--columns",type=int,default=9)
    p.add_argument("--rows",type=int,default=6)
    p.add_argument("--square",type=float,default=.025)
    p.add_argument("--run-id")
    p.add_argument("--episode")
    p.add_argument("--episode-id")
    p.add_argument("--robot-xy",type=float,nargs=2)
    p.add_argument("--robot-yaw",type=float,default=0.)
    p.add_argument("--raw-preview",action="store_true")
    args=p.parse_args()
    if args.task=="calibrate":
        calibrate(args.folder,args.camera,args.columns,args.rows,args.square)
    elif args.task=="align":
        align_tags(args.folder)
        preview(args.folder)
    elif args.task=="localize":
        localize_tags(args.folder,args.run_id,args.camera)
    elif args.task=="track":
        track(args.folder,args.episode,args.episode_id,args.robot_xy,args.robot_yaw)
    elif args.task=="demo_grid":
        demo_grid(args.folder)
    else:
        preview(args.folder,raw_only=args.raw_preview)


if __name__=="__main__":
    main()
