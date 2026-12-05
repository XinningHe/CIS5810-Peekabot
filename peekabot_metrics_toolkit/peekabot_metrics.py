#!/usr/bin/env python3
"""Record, independently annotate, and score the Peekabot native video baseline.

Scoring needs only Python's standard library. Recording/review use the repo's
OpenCV environment. This script never trains or changes the prediction model.
"""

from __future__ import annotations

import argparse
import bisect
import csv
import hashlib
import importlib
import importlib.metadata
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

VERSION = "1.0.1"
CONDITIONS = (
    "continuous",
    "short_occlusion",
    "long_occlusion",
    "reversal",
    "distractor_absence",
)
DEFAULT_HORIZONS = (5.0, 10.0, 20.0, 30.0)


def write_json(path, value):
    """Atomic replacement of tool-owned metadata; never used for system logs."""
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def sha256(path):
    """Hash a local input in bounded chunks without copying large model files."""
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def git(repo, *args):
    """Read local Git metadata; never modify branches, index or remotes."""
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True
    )
    if result.returncode:
        raise ValueError("Cannot read repository provenance: " + result.stderr.strip())
    return result.stdout


def provenance(repo, paths):
    """Record exact revision and hashes; never read credentials/environment."""
    status = git(repo, "status", "--porcelain", "--untracked-files=all")
    untracked = git(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    # Hash untracked source/config files, not arbitrary personal data or weights.
    code_roots = {
        "peekabot",
        "configs",
        "scripts",
        "examples",
        "tests",
        "requirements",
        "peekabot_metrics_toolkit",
    }
    sources = {
        name: sha256(repo / name)
        for name in untracked
        if Path(name).suffix in (".py", ".json", ".yaml", ".yml", ".js", ".toml")
        and (
            Path(name).parts[0] in code_roots
            or (
                Path(name).parent == Path(".") and Path(name).suffix in (".py", ".toml")
            )
        )
        and (repo / name).is_file()
    }
    versions = {}
    for package in (
        "numpy",
        "opencv-python",
        "ultralytics",
        "torch",
        "torchvision",
        "torchreid",
    ):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    return {
        "git_commit": git(repo, "rev-parse", "HEAD").strip(),
        "git_branch": git(repo, "branch", "--show-current").strip(),
        "git_status": status,
        "untracked_source_sha256": sources,
        "input_files": {str(p): sha256(p) for p in paths},
        "python": sys.version,
        "tool_version": VERSION,
        "runtime_environment": {
            "system": platform.system(),
            "machine": platform.machine(),
            "release": platform.release(),
            "packages": versions,
        },
        "tool_sha256": sha256(Path(__file__)),
    }


def recording_fingerprint(meta, args, diff):
    """Group comparable code/config/model/environment/recording settings."""
    payload = {
        "commit": meta["git_commit"],
        "tracked_diff": hashlib.sha256(diff.encode()).hexdigest(),
        "inputs": sorted((Path(k).name, v) for k, v in meta["input_files"].items()),
        "untracked_source": meta.get("untracked_source_sha256", {}),
        "instrumentation": meta.get("tool_sha256", VERSION),
        "python": meta.get("python", sys.version),
        "environment": meta.get("runtime_environment", {}),
        "recording_settings": {
            "device": args.device,
            "headless": args.headless,
            "stationary_camera": args.stationary_camera,
            "motion_policy": getattr(args, "motion_policy", "gap_tolerant"),
            "source_kind": "video" if args.video else "webcam",
            "camera_index": args.camera if not args.video else None,
        },
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest(), payload["recording_settings"]


def record(args):
    """Call the existing video.run() with instrumentation, not a second camera."""
    original_path = sys.path[:]
    try:
        return _record(args)
    finally:
        sys.path[:] = original_path


def _record(args):
    """Own recorder setup/cleanup; leave perception and planning algorithms intact."""
    repo = Path(args.repo).expanduser().resolve()
    if not (repo / "peekabot/recovery/video.py").is_file():
        raise ValueError(
            "--repo must contain peekabot/recovery/video.py (integration branch)"
        )
    paths = []
    for name in ("scene", "checkpoint", "detector_config", "identity_config"):
        path = Path(getattr(args, name)).expanduser()
        path = (repo / path).resolve() if not path.is_absolute() else path.resolve()
        if not path.is_file():
            raise ValueError(f"Missing {name}: {path}")
        setattr(args, name, str(path))
        paths.append(path)
    if args.video:
        video = Path(args.video).expanduser()
        args.video = str(
            (repo / video).resolve() if not video.is_absolute() else video.resolve()
        )
        if not Path(args.video).is_file():
            raise ValueError("Input video does not exist")
    if args.headless and args.select_frame is None:
        raise ValueError(
            "Headless recording requires --select-frame and --select-track-id"
        )
    if (args.select_frame is None) != (args.select_track_id is None):
        raise ValueError("Supply both enrollment options, or neither")
    if args.max_frames < 0 or (args.select_frame is not None and args.select_frame < 0):
        raise ValueError("Frame numbers must be nonnegative")
    if (args.camera is not None and args.camera < 0) or (
        args.select_track_id is not None and args.select_track_id < 0
    ):
        raise ValueError("Camera and selected track IDs must be nonnegative")
    if (
        args.max_frames
        and args.select_frame is not None
        and args.select_frame >= args.max_frames
    ):
        raise ValueError("Enrollment frame must precede the frame limit")
    # Preflight basic video/core imports. Model-initialization failures later
    # remain visible as failed trials, rather than being silently discarded.
    sys.path.insert(0, str(repo))
    import cv2

    from peekabot.detector import DetectorConfig

    runtime = importlib.import_module("peekabot.recovery.video")
    episode = importlib.import_module("peekabot.recovery.episode")
    actual = Path(runtime.__file__).resolve()
    if not actual.is_relative_to(repo):
        raise ValueError(
            "Imported a different Peekabot checkout; use a clean Python process"
        )
    if not hasattr(runtime, "run"):
        raise ValueError("This runtime does not expose video.run(args, log)")
    meta = provenance(repo, paths)
    detector_config = DetectorConfig.from_yaml(args.detector_config)
    weights = Path(detector_config.detector.model_id).expanduser()
    weights = weights if weights.is_absolute() else repo / weights
    if not weights.is_file():
        raise ValueError(
            f"Install the detector weights before baseline capture: {weights}"
        )
    meta["input_files"][str(weights)] = sha256(weights)
    if args.video:
        meta["source_video_sha256"] = sha256(args.video)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = (
        Path(args.root).expanduser().resolve()
        / f"{stamp}_{args.condition}_{uuid.uuid4().hex[:8]}"
    )
    folder.mkdir(parents=True, exist_ok=False)
    diff = git(repo, "diff", "--binary", "HEAD")
    meta["run_fingerprint"], meta["recording_settings"] = recording_fingerprint(
        meta, args, diff
    )
    (folder / "tracked_changes.patch").write_text(diff, encoding="utf-8")
    for key in ("scene", "detector_config", "identity_config"):
        shutil.copyfile(
            getattr(args, key), folder / (key + Path(getattr(args, key)).suffix)
        )
    meta.update(
        schema="peekabot-metrics-session/1",
        created_utc=stamp,
        condition=args.condition,
        policy=args.policy,
        trial_note=args.note,
        repo=str(repo),
        source=args.video or f"camera:{args.camera}",
        status="running",
        trial_id=folder.name,
        instrumentation="raw MJPEG + existing overlay + timestamp index; processed frames only",
        clock="media_t_ns for replay; host acquisition timestamps for live",
        limits="CFR AVI playback is not the live clock; use JSONL timestamps. No sensor-drop estimate.",
    )
    write_json(folder / "manifest.json", meta)
    original_capture = cv2.VideoCapture
    capture_instances = []
    frame_index = (folder / "frames.jsonl").open("x", encoding="utf-8")
    writer = None

    class RecordingCapture:
        def __init__(self, *a, **kw):
            self.capture = original_capture(*a, **kw)
            self.latest = None
            capture_instances.append(self)

        def read(self):
            ok, image = self.capture.read()
            before = time.perf_counter_ns()
            self.latest = image.copy() if ok else None
            self.raw_copy_ns = time.perf_counter_ns() - before
            return ok, image

        def __getattr__(self, name):
            return getattr(self.capture, name)

    class RecordingLog(episode.EpisodeLog):
        pending = None

        def flush_raw(self):
            """Compress after identity processing, so disk I/O does not age its input."""
            nonlocal writer
            if self.pending is None:
                return
            image, cap, metadata = self.pending
            if writer is None:
                nominal_fps = cap.get(cv2.CAP_PROP_FPS)
                if not math.isfinite(nominal_fps) or nominal_fps <= 0:
                    nominal_fps = 30.0
                writer = cv2.VideoWriter(
                    str(folder / "raw.avi"),
                    cv2.VideoWriter_fourcc(*"MJPG"),
                    nominal_fps,
                    (image.shape[1], image.shape[0]),
                )
                if not writer.isOpened():
                    raise RuntimeError("Cannot open raw video writer")
            before = time.perf_counter_ns()
            writer.write(image)
            metadata["raw_write_ns"] = time.perf_counter_ns() - before
            frame_index.write(json.dumps(metadata) + "\n")
            frame_index.flush()
            self.pending = None
            cap.latest = None

        def write(self, kind, **kw):
            if kind == "capture":
                if self.pending is not None:
                    raise RuntimeError("Runtime capture/overlay event contract changed")
                cap = capture_instances[-1]
                if cap.latest is None:
                    raise RuntimeError("Capture/log alignment failed")
                self.pending = (
                    cap.latest,
                    cap,
                    {
                        "frame_id": self.context["frame_id"],
                        "t_capture_ns": self.context["t_capture_ns"],
                        "media_t_ns": kw.get("media_t_ns"),
                        "raw_copy_ns": cap.raw_copy_ns,
                    },
                )
            elif kind == "overlay":
                self.flush_raw()
            return super().write(kind, **kw)

        def close(self):
            try:
                self.flush_raw()  # Preserve a captured frame even if inference failed.
            finally:
                super().close()

    log = RecordingLog(folder / "system.jsonl")
    native = SimpleNamespace(
        camera=args.camera,
        video=args.video,
        scene=args.scene,
        checkpoint=args.checkpoint,
        detector_config=args.detector_config,
        identity_config=args.identity_config,
        device=args.device,
        stationary_camera=args.stationary_camera,
        motion_policy=getattr(args, "motion_policy", "gap_tolerant"),
        headless=args.headless,
        output_video=str(folder / "overlay.avi"),
        max_frames=args.max_frames,
        select_frame=args.select_frame,
        select_track_id=args.select_track_id,
        episode_log=str(folder / "system.jsonl"),
    )
    print(
        f"Recording to {folder}\nClick your target; m=moving, s=stationary, q=finish."
    )
    cv2.VideoCapture = RecordingCapture
    previous_cwd = Path.cwd()
    try:
        os.chdir(repo)  # Match the existing runtime's relative model/config paths.
        log.write(
            "configuration",
            arguments=vars(native),
            metrics_tool_version=VERSION,
            annotations="independent labels; never loaded into runtime",
        )
        runtime.run(native, log)
        meta["status"] = "finished"
    except BaseException as exc:
        meta["status"] = (
            "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed"
        )
        meta["error"] = f"{type(exc).__name__}: {exc}"
        log.write("failure", error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        os.chdir(previous_cwd)
        cv2.VideoCapture = original_capture
        active_error = sys.exc_info()[0] is not None
        cleanup_errors = []
        for close in (
            log.close,
            # log.close() can create the writer while flushing a pending failed
            # frame, so resolve it only after that close operation has run.
            lambda: writer.release() if writer is not None else None,
            frame_index.close,
        ):
            try:
                close()
            except Exception as exc:
                cleanup_errors.append(f"{type(exc).__name__}: {exc}")
        if cleanup_errors:
            meta["cleanup_errors"] = cleanup_errors
            meta["status"] = "failed"
        meta["finished_utc"] = datetime.now(timezone.utc).isoformat()
        meta["episode_id"] = log.episode_id
        write_json(folder / "manifest.json", meta)
        print(f"Saved trial ({meta['status']}): {folder}")
        if cleanup_errors and not active_error:
            raise RuntimeError("Recorder cleanup failed: " + "; ".join(cleanup_errors))


def load_frames(folder):
    """Join actual log events by frame; use capture/media time, not AVI FPS."""
    folder = Path(folder)
    rows, order, episode_id, enrollments = {}, [], None, []
    path = folder / "system.jsonl"
    with path.open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Truncated/invalid system log at line {line_no}"
                ) from exc
            if event.get("schema") != "peekabot-episode/1":
                raise ValueError("Unsupported system-log schema")
            eid = event["episode_id"]
            if episode_id not in (None, eid):
                raise ValueError("Multiple system episodes in one trial")
            episode_id = eid
            if (
                event["kind"] == "operator_action"
                and event["payload"].get("action") == "enroll"
            ):
                enrollments.append(event.get("frame_id"))
            frame = event.get("frame_id")
            if frame is None:
                continue
            if type(frame) is not int or frame < 0:
                raise ValueError("Invalid frame identifier")
            row = rows.setdefault(
                frame,
                {
                    "frame_id": frame,
                    "state": None,
                    "identity": {},
                    "prediction": {},
                    "latency_ms": None,
                },
            )
            payload, kind = event["payload"], event["kind"]
            if kind == "capture":
                if "capture" in row:
                    raise ValueError("Duplicate capture frame")
                row["capture"] = payload
                row["t_ns"] = (
                    payload["media_t_ns"]
                    if payload.get("media_t_ns") is not None
                    else event["t_capture_ns"]
                )
                if type(row["t_ns"]) is not int:
                    raise ValueError("Capture clock is missing")
                row["host_ns"] = event["t_capture_ns"]
                order.append(frame)
            elif kind == "identity":
                row["identity"] = payload["evidence"]
            elif kind == "prediction":
                row["prediction"] = payload
            elif kind == "supervisor":
                row["state"] = payload["snapshot"]["state"]
            elif kind == "overlay":
                row["state"] = payload["supervisor_state"]
                row["latency_ms"] = (
                    event["logged_monotonic_ns"] - event["t_capture_ns"]
                ) / 1e6
    if not order:
        raise ValueError("No captured frames in system log")
    result = [rows[f] for f in order]
    sources = {r["capture"].get("source_id") for r in result}
    if len(sources) != 1:
        raise ValueError("Source changed within a trial")
    for a, b in zip(result, result[1:]):
        if b["frame_id"] <= a["frame_id"] or b["t_ns"] <= a["t_ns"]:
            raise ValueError(
                "Frame IDs and capture/media timestamps must strictly increase"
            )
    for r in result:
        evidence = r["identity"]
        # asdict() omits the target_confirmed property: use the real MATCH enum.
        r["confirmed"] = r["state"] == "TRACK" and evidence.get("status") == "MATCH"
    return result, episode_id, enrollments


def new_labels(rows, eid, step):
    """Create an unfinished sidecar; never infer target truth from system events."""
    return {
        "schema": "peekabot-metrics-labels/1",
        "episode_id": eid,
        "review_complete": False,
        "sample_step": step,
        "start_frame": None,
        "end_frame": rows[-1]["frame_id"],
        "loss_frame": None,
        "first_visible_frame": None,
        "no_return": False,
        "annotator": "",
        "frames": {},
    }


def read_labels(folder, rows, eid, step=1):
    """Require an independent sidecar to match the recorded episode/schema."""
    path = Path(folder) / "labels.json"
    labels = (
        json.loads(path.read_text()) if path.exists() else new_labels(rows, eid, step)
    )
    if (
        labels.get("schema") != "peekabot-metrics-labels/1"
        or labels.get("episode_id") != eid
    ):
        raise ValueError("Labels belong to a different episode or schema")
    return labels


def selected_rows(rows, labels):
    """Select the human-marked evaluation interval without changing system data."""
    start, end = labels.get("start_frame"), labels.get("end_frame")
    if start is None:
        raise ValueError("Mark evaluation start after target enrollment (s)")
    by_id = {r["frame_id"]: r for r in rows}
    if start not in by_id or end not in by_id or start > end:
        raise ValueError("Invalid evaluation start/end")
    return [r for r in rows if start <= r["frame_id"] <= end]


def required_review(rows, labels):
    """Sample visible coverage, but review EVERY actual confirmation after loss."""
    selected = selected_rows(rows, labels)
    step = labels["sample_step"]
    if type(step) is not int or step < 1:
        raise ValueError("sample_step must be a positive integer")
    required = {r["frame_id"] for r in selected[::step]}
    required.add(selected[-1]["frame_id"])
    loss = labels.get("loss_frame")
    if loss is not None:
        required.update(
            r["frame_id"] for r in selected if r["confirmed"] and r["frame_id"] >= loss
        )
    for field in ("loss_frame", "first_visible_frame"):
        if labels.get(field) is not None:
            required.add(labels[field])
    return required


def validate_labels(rows, labels, condition, enrollments=()):
    """Reject ambiguous reviews, invalid boxes and multi-loss/reselection trials."""
    selected = selected_rows(rows, labels)
    by_id = {r["frame_id"]: r for r in selected}
    if len(enrollments) > 1:
        raise ValueError(
            "More than one enrollment: record separate trials for reselection"
        )
    if not enrollments:
        raise ValueError(
            "Exactly one target enrollment is required for baseline scoring"
        )
    if enrollments and (
        enrollments[0] is None or labels["start_frame"] < enrollments[0]
    ):
        raise ValueError("Evaluation starts before enrollment")
    loss, returned = labels.get("loss_frame"), labels.get("first_visible_frame")
    if condition == "continuous":
        if loss is not None or returned is not None or labels.get("no_return"):
            raise ValueError("Continuous trial must not have loss/reappearance markers")
    else:
        if loss not in by_id:
            raise ValueError("Mark the first truly missing/occluded target frame (l)")
        if returned is None and not labels.get("no_return"):
            raise ValueError("Mark first reappearance (r), or declare no return (x)")
        if returned is not None and (returned not in by_id or returned <= loss):
            raise ValueError(
                "Reappearance must follow loss inside the evaluation interval"
            )
        if returned is not None and labels.get("no_return"):
            raise ValueError("Reappearance and no-return are mutually exclusive")
    if not labels.get("annotator", "").strip():
        raise ValueError("An annotator name is required")
    for fid in required_review(rows, labels):
        if fid not in by_id:
            raise ValueError("Marker outside evaluation range")
        r = by_id[fid]
        truth = labels["frames"].get(str(fid), {})
        if truth.get("visibility") not in ("visible", "absent"):
            raise ValueError(f"Frame {fid}: visibility is unreviewed")
        verdict = truth.get("confirmation")
        if r["confirmed"] and verdict not in ("correct", "wrong"):
            raise ValueError(
                f"Frame {fid}: judge the current confirmation correct (c) or wrong (w)"
            )
        if r["confirmed"] and truth["visibility"] == "absent" and verdict != "wrong":
            raise ValueError(
                f"Frame {fid}: absent target cannot be correctly confirmed"
            )
        box = truth.get("bbox")
        if box is not None:
            if len(box) != 4 or not all(
                isinstance(x, (int, float)) and math.isfinite(x) for x in box
            ):
                raise ValueError(f"Frame {fid}: invalid ground-truth bounding box")
            width, height = r["capture"]["image_size"]
            if not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
                raise ValueError(f"Frame {fid}: ground-truth box outside the image")
    if loss is not None and labels["frames"][str(loss)]["visibility"] != "absent":
        raise ValueError("Loss marker must be on an absent-target frame")
    if (
        returned is not None
        and labels["frames"][str(returned)]["visibility"] != "visible"
    ):
        raise ValueError("Reappearance marker must be on a visible-target frame")
    # Forecast targets can be between coverage samples. Validate every supplied
    # in-range box, not just those selected by the coverage sampling interval.
    for fid_s, truth in labels["frames"].items():
        fid = int(fid_s)
        box = truth.get("bbox")
        if fid in by_id and box is not None:
            if len(box) != 4 or not all(
                type(x) in (int, float) and math.isfinite(x) for x in box
            ):
                raise ValueError(f"Frame {fid}: invalid ground-truth bounding box")
            width, height = by_id[fid]["capture"]["image_size"]
            if not (0 <= box[0] < box[2] <= width and 0 <= box[1] < box[3] <= height):
                raise ValueError(f"Frame {fid}: ground-truth box outside the image")
    # Earlier-return mistakes bias delay metrics, so reject contradictory labels.
    if loss is not None:
        for fid_s, truth in labels["frames"].items():
            fid = int(fid_s)
            if fid in by_id and fid >= loss and (returned is None or fid < returned):
                if truth.get("visibility") == "visible":
                    raise ValueError(
                        f"Frame {fid} is visible before declared first reappearance"
                    )
            if (
                fid in by_id
                and returned is not None
                and fid > returned
                and truth.get("visibility") == "absent"
            ):
                raise ValueError(
                    "A second loss needs a separate trial or an earlier evaluation end"
                )
    return selected


def annotate(args):
    """Review raw frames manually; write labels separately from immutable evidence."""
    import cv2

    folder = Path(args.session).resolve()
    rows, eid, enrollments = load_frames(folder)
    manifest = json.loads((folder / "manifest.json").read_text())
    labels = read_labels(folder, rows, eid, args.step)
    labels["annotator"] = args.annotator
    labels["review_complete"] = False
    labels["sample_step"] = args.step
    capture = cv2.VideoCapture(str(folder / "raw.avi"))
    if not capture.isOpened():
        raise ValueError("Cannot open raw.avi")
    video_count = round(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    if video_count != len(rows):
        capture.release()
        raise ValueError(
            f"Raw/log frame mismatch: video={video_count}, log={len(rows)}"
        )
    index, range_start = 0, None
    drag = [None, None]
    scale = [1.0]
    window = "Peekabot baseline review"
    message = (
        "Mark s after enrollment. Raw video; system evidence shown for review only."
    )

    def truth():
        return labels["frames"].setdefault(
            str(rows[index]["frame_id"]),
            {"visibility": "unknown", "confirmation": "unknown", "bbox": None},
        )

    def mouse(event, x, y, flags, param):
        nonlocal message
        if y < 140:
            return
        p = (x / scale[0], (y - 140) / scale[0])
        if event == cv2.EVENT_LBUTTONDOWN:
            drag[:] = [p, None]
        elif event == cv2.EVENT_LBUTTONUP and drag[0] is not None:
            a, b = drag[0], p
            w, h = rows[index]["capture"]["image_size"]
            box = [
                max(0, min(w, min(a[0], b[0]))),
                max(0, min(h, min(a[1], b[1]))),
                max(0, min(w, max(a[0], b[0]))),
                max(0, min(h, max(a[1], b[1]))),
            ]
            if box[2] > box[0] + 2 and box[3] > box[1] + 2:
                truth().update(visibility="visible", bbox=box)
                message = "Independent target box saved. Draw the target, not the predicted region."
            drag[:] = [None, None]

    try:
        cv2.namedWindow(window)
        cv2.setMouseCallback(window, mouse)
        while True:
            r = rows[index]
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, image = capture.read()
            if not ok:
                raise ValueError(f"Cannot decode raw video frame {index}")
            scale[0] = min(1.0, 1100 / image.shape[1], 650 / image.shape[0])
            # Draw system candidate evidence; independent target box is blue.
            evidence = r["identity"]
            for tr in r["capture"].get("tracks") or []:
                if tr["track_id"] == evidence.get("candidate_track_id"):
                    x1, y1, x2, y2 = map(round, tr["bbox_xyxy"])
                    cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 255), 2)
                    cv2.putText(
                        image,
                        "SYSTEM CANDIDATE",
                        (x1, max(15, y1)),
                        0,
                        0.5,
                        (0, 255, 255),
                        1,
                    )
            t = truth()
            if t.get("bbox"):
                x1, y1, x2, y2 = map(round, t["bbox"])
                cv2.rectangle(image, (x1, y1), (x2, y2), (255, 120, 0), 2)
            image = cv2.resize(image, None, fx=scale[0], fy=scale[0])
            canvas = cv2.copyMakeBorder(
                image,
                140,
                0,
                0,
                max(0, 1100 - image.shape[1]),
                cv2.BORDER_CONSTANT,
                value=(25, 25, 25),
            )
            texts = [
                f"frame={r['frame_id']}  time={(r['t_ns'] - rows[0]['t_ns']) / 1e9:.3f}s  state={r['state']}  MATCH={evidence.get('status')}  CONFIRMED={r['confirmed']}",
                f"Truth: {t['visibility']} / {t['confirmation']}  start={labels['start_frame']} loss={labels['loss_frame']} return={labels['first_visible_frame']} end={labels['end_frame']}",
                "1 visible | 0 absent | u unknown | c correct identity | w wrong identity | drag target box (optional)",
                "s start | l loss | r first-visible | x no-return | e end | a/d +/-1 | p/n +/-step | b range-start | f fill-range",
                "Enter validate/finalize | q save unfinished | " + message,
            ]
            for j, text in enumerate(texts):
                cv2.putText(
                    canvas, text[:155], (8, 22 + j * 25), 0, 0.45, (240, 240, 240), 1
                )
            cv2.imshow(window, canvas)
            key = cv2.waitKey(0) & 0xFF
            if key in (ord("a"), ord("d"), ord("p"), ord("n")):
                delta = {
                    ord("a"): -1,
                    ord("d"): 1,
                    ord("p"): -args.step,
                    ord("n"): args.step,
                }[key]
                index = max(0, min(len(rows) - 1, index + delta))
            elif key == ord("1"):
                t["visibility"] = "visible"
            elif key == ord("0"):
                t.update(
                    visibility="absent",
                    confirmation="wrong" if r["confirmed"] else "none",
                    bbox=None,
                )
            elif key == ord("u"):
                t.update(visibility="unknown", confirmation="unknown", bbox=None)
            elif key == ord("c"):
                if r["confirmed"]:
                    t.update(visibility="visible", confirmation="correct")
                else:
                    message = "No current MATCH+TRACK confirmation to judge."
            elif key == ord("w"):
                if r["confirmed"]:
                    t["confirmation"] = "wrong"
                else:
                    message = "No current MATCH+TRACK confirmation to judge."
            elif key == ord("s"):
                labels["start_frame"] = r["frame_id"]
            elif key == ord("e"):
                labels["end_frame"] = r["frame_id"]
            elif key == ord("l"):
                labels["loss_frame"] = r["frame_id"]
                t.update(
                    visibility="absent",
                    confirmation="wrong" if r["confirmed"] else "none",
                    bbox=None,
                )
            elif key == ord("r"):
                labels.update(first_visible_frame=r["frame_id"], no_return=False)
                t["visibility"] = "visible"
            elif key == ord("x"):
                labels.update(first_visible_frame=None, no_return=True)
            elif key == ord("b"):
                range_start = index
                message = "Range start set. Inspect the segment, then f copies the current truth across it."
            elif key == ord("f"):
                if range_start is None:
                    message = "Set range start with b first."
                else:
                    lo, hi = sorted((range_start, index))
                    if t["visibility"] == "unknown":
                        message = "Label the current frame first."
                    elif any(v["confirmed"] for v in rows[lo : hi + 1]) and t[
                        "confirmation"
                    ] not in ("correct", "wrong"):
                        message = "Range contains confirmations: judge correct/wrong before filling."
                    elif t["visibility"] == "absent" and t["confirmation"] == "correct":
                        message = "An absent target cannot be correctly confirmed."
                    else:
                        for v in rows[lo : hi + 1]:
                            labels["frames"][str(v["frame_id"])] = {
                                "visibility": t["visibility"],
                                "confirmation": t["confirmation"]
                                if v["confirmed"]
                                else "none",
                                "bbox": None,
                            }
                        range_start = None
                        message = (
                            "Range labelled; boxes were not copied between frames."
                        )
            elif key in (10, 13):
                try:
                    validate_labels(rows, labels, manifest["condition"], enrollments)
                    labels["review_complete"] = True
                    write_json(folder / "labels.json", labels)
                    print("Review finalized. Next: score this session.")
                    break
                except ValueError as exc:
                    message = str(exc)
                    # Jump to first required unreviewed point for convenience.
                    try:
                        needed = sorted(required_review(rows, labels))
                        missing = [
                            f
                            for f in needed
                            if labels["frames"].get(str(f), {}).get("visibility")
                            not in ("visible", "absent")
                            or (
                                next(v for v in rows if v["frame_id"] == f)["confirmed"]
                                and labels["frames"].get(str(f), {}).get("confirmation")
                                not in ("correct", "wrong")
                            )
                        ]
                        if missing:
                            index = next(
                                i
                                for i, v in enumerate(rows)
                                if v["frame_id"] == missing[0]
                            )
                    except ValueError:
                        pass
            elif key in (ord("q"), 27):
                write_json(folder / "labels.json", labels)
                print("Saved unfinished review. Resume with the same annotate command.")
                break
            labels["updated_utc"] = datetime.now(timezone.utc).isoformat()
            write_json(folder / "labels.json", labels)
    finally:
        capture.release()
        cv2.destroyAllWindows()


def percentile(values, p):
    """Return a linearly interpolated sample percentile, or None without samples."""
    values = sorted(values)
    if not values:
        return None
    point = (len(values) - 1) * p
    low, high = math.floor(point), math.ceil(point)
    return values[low] + (values[high] - values[low]) * (point - low)


def score_session(folder):
    """Join logs and human labels; retain incomplete/censored outcomes explicitly."""
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text())
    rows, eid, enrollments = load_frames(folder)
    labels = read_labels(folder, rows, eid)
    try:
        selected = selected_rows(rows, labels)
    except ValueError:
        # Keep newly recorded/unreviewed sessions in the trial inventory.
        selected = rows
    complete = labels.get("review_complete") is True
    reason = None
    try:
        validate_labels(rows, labels, manifest["condition"], enrollments)
    except ValueError as exc:
        complete, reason = False, str(exc)
    if not complete and reason is None:
        reason = "Review not finalized"
    by_id = {r["frame_id"]: r for r in rows}
    truth = labels["frames"]
    loss_id, return_id = labels.get("loss_frame"), labels.get("first_visible_frame")
    loss = by_id.get(loss_id)
    returned = by_id.get(return_id)
    # Complete review includes every confirmation after loss, so exact event
    # timing isn't estimated from sparse coverage samples.
    correct = [
        r
        for r in selected
        if r["confirmed"]
        and truth.get(str(r["frame_id"]), {}).get("confirmation") == "correct"
        and truth.get(str(r["frame_id"]), {}).get("visibility") == "visible"
    ]
    recovered = next(
        (
            r
            for r in correct
            if loss and returned and r["frame_id"] >= returned["frame_id"]
        ),
        None,
    )
    recovery_s = (
        (recovered["t_ns"] - loss["t_ns"]) / 1e9 if recovered and complete else None
    )
    delay_s = (
        (recovered["t_ns"] - returned["t_ns"]) / 1e9 if recovered and complete else None
    )
    wrong = [
        r
        for r in selected
        if r["confirmed"]
        and truth.get(str(r["frame_id"]), {}).get("confirmation") == "wrong"
    ]
    wrong_after = [r for r in wrong if loss and r["frame_id"] >= loss["frame_id"]]
    # Report sample-frame coverage without pretending it is time-weighted or
    # full-frame coverage when the user selects step > 1.
    sample = selected[:: labels["sample_step"]]
    if selected[-1] not in sample:
        sample.append(selected[-1])
    visible = [
        r
        for r in sample
        if truth.get(str(r["frame_id"]), {}).get("visibility") == "visible"
    ]
    visible_correct = [r for r in visible if r in correct]
    absent = [
        r
        for r in sample
        if truth.get(str(r["frame_id"]), {}).get("visibility") == "absent"
    ]
    absent_confirmed = [r for r in absent if r["confirmed"]]
    hidden_short = [
        r
        for r in selected
        if loss
        and r["t_ns"] >= loss["t_ns"]
        and r["t_ns"] - loss["t_ns"] <= 1_500_000_000
        and (returned is None or r["frame_id"] < returned["frame_id"])
    ]
    available = [r for r in hidden_short if r["prediction"].get("value") is not None]
    latency = [
        r["latency_ms"]
        for r in selected
        if r["latency_ms"] is not None and r["latency_ms"] >= 0
    ]
    duration = (selected[-1]["t_ns"] - selected[0]["t_ns"]) / 1e9
    elapsed = (selected[-1]["t_ns"] - loss["t_ns"]) / 1e9 if loss else None
    result = {
        "trial_id": manifest.get("trial_id", folder.name),
        "condition": manifest["condition"],
        "policy": manifest.get("policy", "current_baseline"),
        "git_commit": manifest.get("git_commit"),
        "run_fingerprint": manifest.get("run_fingerprint", manifest.get("git_commit")),
        "run_status": manifest.get("status"),
        "review_complete": complete,
        "unscored_reason": reason,
        "episode_id": eid,
        "evaluation_frames": len(selected),
        "coverage_sample_step": labels["sample_step"],
        "reviewed_visible_samples": len(visible),
        "visible_correct_samples": len(visible_correct),
        "visible_sample_coverage": len(visible_correct) / len(visible)
        if complete and visible
        else None,
        "reviewed_absent_samples": len(absent),
        "false_present_sample_rate": len(absent_confirmed) / len(absent)
        if complete and absent
        else None,
        "loss_registered_by_supervisor": any(
            r["state"] != "TRACK"
            for r in selected
            if loss
            and r["frame_id"] >= loss["frame_id"]
            and (returned is None or r["frame_id"] < return_id)
        ),
        "correct_recovery": bool(recovered) if complete and loss else None,
        "loss_to_confirmation_s": recovery_s,
        "visible_to_confirmation_s": delay_s,
        "any_wrong_confirmation": bool(wrong) if complete else None,
        "wrong_confirmation_after_loss": bool(wrong_after)
        if complete and loss
        else None,
        "hidden_short_frames": len(hidden_short),
        "prediction_available_frames": len(available),
        "prediction_availability": len(available) / len(hidden_short)
        if hidden_short
        else None,
        "prediction_camera_declared_stationary_fraction": sum(
            bool(r["prediction"].get("stationary")) for r in hidden_short
        )
        / len(hidden_short)
        if hidden_short
        else None,
        "prediction_zero_velocity_fraction": sum(
            math.hypot(*r["prediction"]["value"]["velocity_px_s"]) < 1e-9
            for r in available
        )
        / len(available)
        if available
        else None,
        "acquisition_to_overlay_log_p50_ms": percentile(latency, 0.5),
        "acquisition_to_overlay_log_p95_ms": percentile(latency, 0.95),
        "processed_fps": (len(selected) - 1) / duration if duration else None,
        "evaluation_duration_s": duration,
        "observed_after_loss_s": elapsed,
        "actual_travel_m": None,
        "sensor_dropped_frames": None,
    }
    for horizon in DEFAULT_HORIZONS:
        # A nonrecovered trial stopped before T is right-censored, not failure.
        result[f"recovery_at_{int(horizon)}s"] = (
            recovery_s <= horizon
            if recovery_s is not None
            else False
            if complete and loss and elapsed >= horizon
            else None
        )
    return result, rows, labels


def write_csv(path, rows):
    """Export the union of metric fields without silently dropping trial columns."""
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        if keys:
            writer = csv.DictWriter(stream, fieldnames=keys)
            writer.writeheader()
            writer.writerows(rows)


def score(args):
    """Recompute one trial and its per-frame evidence/label CSV exports."""
    folder = Path(args.session).resolve()
    result, rows, labels = score_session(folder)
    write_json(folder / "metrics.json", result)
    write_csv(folder / "metrics.csv", [result])
    exported = []
    for r in rows:
        t = labels["frames"].get(str(r["frame_id"]), {})
        p = r["prediction"].get("value")
        exported.append(
            {
                "frame_id": r["frame_id"],
                "t_ns": r["t_ns"],
                "state": r["state"],
                "current_confirmed": r["confirmed"],
                "identity_status": r["identity"].get("status"),
                "bound_track_id": r["identity"].get("bound_track_id"),
                "candidate_track_id": r["identity"].get("candidate_track_id"),
                "prediction_available": p is not None,
                "seconds_missing": p.get("seconds_missing") if p else None,
                "acquisition_to_overlay_log_ms": r["latency_ms"],
                "visibility_gt": t.get("visibility", "unreviewed"),
                "confirmation_gt": t.get("confirmation", "unreviewed"),
            }
        )
    write_csv(folder / "frames.csv", exported)
    print(json.dumps(result, indent=2))


def forecast(args):
    """Causal synthetic withholding: extrapolate recorded anchor, no future input."""
    folder = Path(args.session).resolve()
    if (
        not math.isfinite(args.tolerance)
        or args.tolerance < 0
        or not args.horizons
        or not all(math.isfinite(h) and 0 < h <= 1.5 for h in args.horizons)
    ):
        raise ValueError(
            "Forecast horizons must be >0 and <=1.5s; tolerance must be finite and nonnegative"
        )
    rows, eid, enrollments = load_frames(folder)
    labels = read_labels(folder, rows, eid)
    manifest = json.loads((folder / "manifest.json").read_text())
    if (
        manifest["condition"] != "continuous"
        or labels.get("review_complete") is not True
    ):
        raise ValueError(
            "Forecast evaluation requires a finalized continuous-visibility review"
        )
    selected = validate_labels(rows, labels, "continuous", enrollments)
    times = [r["t_ns"] for r in selected]
    results = []
    candidate_counts = {h: 0 for h in args.horizons}
    for i, anchor in enumerate(selected):
        p = anchor["prediction"].get("value")
        if (
            labels["frames"].get(str(anchor["frame_id"]), {}).get("visibility")
            != "visible"
        ):
            continue
        for horizon in args.horizons:
            wanted = anchor["t_ns"] + round(horizon * 1e9)
            j = bisect.bisect_left(times, wanted)
            candidates = [k for k in (j - 1, j) if i < k < len(selected)]
            if not candidates:
                continue
            k = min(candidates, key=lambda n: abs(times[n] - wanted))
            actual_h = (times[k] - anchor["t_ns"]) / 1e9
            if actual_h > 1.5:
                continue  # Nearest-frame tolerance must not extend the model horizon.
            if abs(actual_h - horizon) > args.tolerance:
                continue
            if any(
                labels["frames"].get(str(r["frame_id"]), {}).get("visibility")
                != "visible"
                or not r["prediction"].get("stationary")
                for r in selected[i : k + 1]
            ):
                continue
            target = selected[k]
            box = labels["frames"].get(str(target["frame_id"]), {}).get("bbox")
            if not box:
                continue
            candidate_counts[horizon] += 1
            if not p or p["seconds_missing"] > 1e-6:
                continue
            if p["seconds_missing"] + actual_h > 1.5:
                continue
            gx, gy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            # The anchor's velocity and centre are the only runtime inputs.
            x = p["center"][0] + p["velocity_px_s"][0] * actual_h
            y = p["center"][1] + p["velocity_px_s"][1] * actual_h
            baseline = math.hypot(p["center"][0] - gx, p["center"][1] - gy)
            error = math.hypot(x - gx, y - gy)
            diagonal = math.hypot(box[2] - box[0], box[3] - box[1])
            # ADE uses only independently boxed future frames; both methods
            # share exactly the same points. FDE remains the horizon endpoint.
            cv_errors, hold_errors = [], []
            for intermediate in selected[i + 1 : k + 1]:
                ibox = (
                    labels["frames"].get(str(intermediate["frame_id"]), {}).get("bbox")
                )
                if ibox:
                    dt = (intermediate["t_ns"] - anchor["t_ns"]) / 1e9
                    target_center = ((ibox[0] + ibox[2]) / 2, (ibox[1] + ibox[3]) / 2)
                    cv_errors.append(
                        math.hypot(
                            *[
                                p["center"][axis]
                                + p["velocity_px_s"][axis] * dt
                                - target_center[axis]
                                for axis in (0, 1)
                            ]
                        )
                    )
                    hold_errors.append(
                        math.hypot(
                            *[
                                p["center"][axis] - target_center[axis]
                                for axis in (0, 1)
                            ]
                        )
                    )
            results.append(
                {
                    "anchor_frame": anchor["frame_id"],
                    "target_frame": target["frame_id"],
                    "requested_horizon_s": horizon,
                    "actual_horizon_s": actual_h,
                    "cv_error_px": error,
                    "fde_px": error,
                    "hold_fde_px": baseline,
                    "ade_px": statistics.mean(cv_errors),
                    "hold_ade_px": statistics.mean(hold_errors),
                    "ade_labeled_points": len(cv_errors),
                    "hold_last_error_px": baseline,
                    "cv_error_over_gt_box_diagonal": error / diagonal,
                    "cv_better_than_hold": error < baseline,
                }
            )
    write_csv(folder / "forecast_pairs.csv", results)
    summary = []
    for h in args.horizons:
        values = [r for r in results if r["requested_horizon_s"] == h]
        summary.append(
            {
                "horizon_s": h,
                "pairs": len(values),
                "candidate_anchor_count": candidate_counts[h],
                "eligible_pair_fraction": len(values) / candidate_counts[h]
                if candidate_counts[h]
                else None,
                "ade_px": statistics.mean(r["ade_px"] for r in values)
                if values
                else None,
                "fde_px": statistics.mean(r["fde_px"] for r in values)
                if values
                else None,
                "hold_ade_px": statistics.mean(r["hold_ade_px"] for r in values)
                if values
                else None,
                "hold_fde_px": statistics.mean(r["hold_fde_px"] for r in values)
                if values
                else None,
                "mean_cv_error_px": statistics.mean(r["cv_error_px"] for r in values)
                if values
                else None,
                "mean_hold_last_error_px": statistics.mean(
                    r["hold_last_error_px"] for r in values
                )
                if values
                else None,
                "median_cv_error_px": percentile(
                    [r["cv_error_px"] for r in values], 0.5
                ),
            }
        )
    write_csv(folder / "forecast_summary.csv", summary)
    print(json.dumps(summary, indent=2))
    if not results:
        print(
            "No eligible pairs. Label visible intervals and draw independent future target boxes; check stationary/prediction availability."
        )


def wilson(successes, n):
    """Return a 95% Wilson binomial interval, not a repeated-frame interval."""
    if not n:
        return None, None
    z = 1.959963984540054
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def summary(args):
    """Recompute grouped trial reports from source logs and independent labels."""
    root = Path(args.root).resolve()
    output = Path(args.output).resolve() if args.output else root / "reports"
    output.mkdir(parents=True, exist_ok=True)
    trials, problems = [], []
    for path in sorted(root.glob("*/manifest.json")):
        try:
            result, _, _ = score_session(path.parent)
            trials.append(result)
        except (ValueError, KeyError, OSError) as exc:
            problems.append({"trial_id": path.parent.name, "reason": str(exc)})
    write_csv(output / "trials.csv", trials)
    groups = {}
    for row in trials:
        key = row["policy"], row["condition"], row["git_commit"], row["run_fingerprint"]
        groups.setdefault(key, []).append(row)
    aggregated = []
    for (policy, condition, commit, fingerprint), group in groups.items():
        complete = [r for r in group if r["review_complete"]]
        item = {
            "policy": policy,
            "condition": condition,
            "git_commit": commit,
            "run_fingerprint": fingerprint,
            "recorded_trials": len(group),
            "reviewed_trials": len(complete),
            "unscored_trials": len(group) - len(complete),
            "failed_or_interrupted_runs": sum(
                r["run_status"] != "finished" for r in group
            ),
        }
        for h in DEFAULT_HORIZONS:
            key = f"recovery_at_{int(h)}s"
            eligible = [r for r in complete if r[key] is not None]
            n, successes = len(eligible), sum(r[key] for r in eligible)
            lo, hi = wilson(successes, n)
            item.update(
                {
                    key + "_successes": successes,
                    key + "_evaluable_n": n,
                    key + "_censored_or_na_n": len(complete) - n,
                    key + "_rate": successes / n if n else None,
                    key + "_wilson95_low": lo,
                    key + "_wilson95_high": hi,
                }
            )
        loss = [r for r in complete if r["wrong_confirmation_after_loss"] is not None]
        item["wrong_after_loss_trials"] = sum(
            r["wrong_confirmation_after_loss"] for r in loss
        )
        item["loss_trials_n"] = len(loss)
        item["wrong_after_loss_trial_rate"] = (
            item["wrong_after_loss_trials"] / len(loss) if loss else None
        )
        recovered_times = [
            r["loss_to_confirmation_s"]
            for r in complete
            if r["loss_to_confirmation_s"] is not None
        ]
        item["successful_recovery_n"] = len(recovered_times)
        item["successful_recovery_median_s"] = percentile(recovered_times, 0.5)
        item["successful_recovery_p90_s"] = percentile(recovered_times, 0.9)
        for key in (
            "visible_sample_coverage",
            "false_present_sample_rate",
            "prediction_availability",
            "visible_to_confirmation_s",
            "processed_fps",
            "acquisition_to_overlay_log_p95_ms",
        ):
            values = [r[key] for r in complete if r[key] is not None]
            item[key + "_trial_mean"] = statistics.mean(values) if values else None
            item[key + "_trial_n"] = len(values)
        aggregated.append(item)
    write_csv(output / "summary.csv", aggregated)
    write_json(output / "unreadable_trials.json", problems)
    print(
        f"Wrote {len(trials)} trial rows, {len(aggregated)} groups; {len(problems)} unreadable trials to {output}"
    )


def main():
    """Expose recording, annotation and stdlib-only scoring/report commands."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser(
        "record",
        help="Launch existing native pipeline and save paired raw/overlay video",
    )
    p.add_argument("--repo", default=".")
    p.add_argument("--root", default="baseline_runs")
    p.add_argument("--condition", choices=CONDITIONS, required=True)
    p.add_argument("--policy", default="current_baseline")
    p.add_argument("--note", default="")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--camera", type=int)
    source.add_argument("--video")
    p.add_argument("--scene", default="configs/recovery_demo.json")
    p.add_argument("--checkpoint", required=True)
    p.add_argument("--detector-config", default="configs/detector_baseline.yaml")
    p.add_argument("--identity-config", default="configs/identity_baseline.yaml")
    p.add_argument("--device", choices=("cpu", "auto", "mps"), default="cpu")
    p.add_argument(
        "--motion-policy", choices=("baseline", "gap_tolerant"), default="gap_tolerant"
    )
    p.add_argument("--stationary-camera", action="store_true")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--max-frames", type=int, default=0)
    p.add_argument("--select-frame", type=int)
    p.add_argument("--select-track-id", type=int)
    p.set_defaults(func=record)
    p = sub.add_parser("annotate", help="Review raw frames and label independent truth")
    p.add_argument("session")
    p.add_argument("--annotator", required=True)
    p.add_argument(
        "--step",
        type=int,
        default=1,
        help="Coverage sample step; post-loss confirmations still require exhaustive review",
    )
    p.set_defaults(func=annotate)
    p = sub.add_parser("score", help="Compute one trial's metrics")
    p.add_argument("session")
    p.set_defaults(func=score)
    p = sub.add_parser(
        "forecast",
        help="Compare causal CV forecast with hold-last using independent visible boxes",
    )
    p.add_argument("session")
    p.add_argument("--horizons", nargs="+", type=float, default=[0.5, 1.0])
    p.add_argument("--tolerance", type=float, default=0.1)
    p.set_defaults(func=forecast)
    p = sub.add_parser("summary", help="Recompute maintained trial/group CSV reports")
    p.add_argument("--root", default="baseline_runs")
    p.add_argument("--output")
    p.set_defaults(func=summary)
    p = sub.add_parser(
        "scene-score", help="Compare logged floor measurements with separate held-out truth"
    )
    p.add_argument("episode", help="System episode JSONL containing scene_measurement events")
    p.add_argument("--labels", required=True, help="Independent peekabot-scene-truth/1 JSON")
    p.add_argument("--output", required=True, help="Measurement CSV; summary JSON is a sibling")
    # Keep this import offline-only and support both installed and direct-script use.
    if __package__:
        from .scene_metrics import scene_score
    else:
        from scene_metrics import scene_score
    p.set_defaults(func=scene_score)
    args = parser.parse_args()
    if getattr(args, "step", 1) < 1:
        parser.error("--step must be positive")
    if hasattr(args, "horizons") and (
        not math.isfinite(args.tolerance)
        or args.tolerance < 0
        or not all(math.isfinite(h) and 0 < h <= 1.5 for h in args.horizons)
    ):
        parser.error(
            "Forecast horizons must be finite, >0 and <=1.5s; tolerance must be nonnegative"
        )
    try:
        args.func(args)
    except (ValueError, OSError, ImportError, KeyError, RuntimeError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
