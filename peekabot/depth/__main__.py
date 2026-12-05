"""Saved-frame inference, checkerboard intrinsics and independent range scoring."""

import argparse
import glob
import json
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

import numpy as np

from .contracts import Camera, Frame
from .evaluation import score_files
from .measurement import Selection, measure_surface


def calibrate(args):
    """Fit OpenCV intrinsics from >=10 diverse checkerboard images, never floor truth.

    Board dimensions are internal corner counts; square_size is metres. All images
    must share raw resolution. Reprojection RMS is training fit, not range accuracy.
    Writes opencv distortion/K with named camera, dimensions and a unique ID.
    """
    import cv2

    obj = np.zeros((args.columns * args.rows, 3), np.float32)
    obj[:, :2] = (
        np.mgrid[: args.columns, : args.rows].T.reshape(-1, 2) * args.square_size
    )
    objects = []
    points = []
    size = None
    for name in sorted(glob.glob(args.images)):
        image = cv2.imread(name)
        if image is None:
            raise ValueError("Unreadable calibration image: " + name)
        dims = image.shape[1::-1]
        if size and dims != size:
            raise ValueError("Mixed calibration resolutions")
        size = dims
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        found, corners = cv2.findChessboardCorners(gray, (args.columns, args.rows))
        if found:
            corners = cv2.cornerSubPix(
                gray,
                corners,
                (11, 11),
                (-1, -1),
                (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001),
            )
            objects.append(obj)
            points.append(corners)
    if len(points) < 10:
        raise ValueError("Need >=10 detected checkerboards at varied positions/tilts")
    rms, k, d, _, _ = cv2.calibrateCamera(objects, points, size, None, None)
    if not np.isfinite(rms) or rms > 1:
        raise ValueError(
            "Intrinsic reprojection RMS >1 pixel; improve calibration images"
        )
    camera = Camera(
        args.camera_key, str(uuid4()), *size, tuple(k.ravel()), tuple(d.ravel())
    )
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(dict(schema="peekabot-intrinsics/1", **asdict(camera)), indent=2)
        + "\n"
    )
    print(
        json.dumps(
            dict(
                calibration_id=camera.calibration_id,
                fit_rms_px=rms,
                views=len(points),
                warning="Training fit, not held-out range accuracy",
            )
        )
    )


def infer(args):
    """Run the real metric model on full saved frames and record every requested sample.

    Selection JSON never contains truth. It binds sample/placement IDs to frame
    IDs and raw pixel points. Optional K undistorts the entire frame and point
    consistently. Raw axis-depth NPY and exact input PNG support later review.
    """
    import cv2

    from .backend import MetricBackend
    from .recording import save_sample

    selections = json.loads(Path(args.selections).read_text())
    if selections.get("schema") != "peekabot-depth-selections/1":
        raise ValueError("Unknown selection schema")
    samples = selections.get("samples", [])
    ids = [s["sample_id"] for s in samples]
    if not samples or len(set(ids)) != len(ids):
        raise ValueError("Need unique selected sample IDs")
    for s in samples:
        if type(s["frame_id"]) is not int or s["frame_id"] < 0:
            raise ValueError("Invalid frame ID")
    camera = Camera.load(args.camera) if args.camera else None
    backend = MetricBackend(args.source, args.checkpoint, args.device, args.input_size)
    output = Path(args.output)
    if output.exists():
        raise ValueError("Use a new output folder; never overwrite a trial")
    output.mkdir(parents=True)
    run = str(uuid4())
    capture = None
    index = 0
    attempted = set()
    try:
        if args.image:
            images = [cv2.imread(args.image)]
        else:
            capture = cv2.VideoCapture(args.video)
            if not capture.isOpened():
                raise ValueError("Video failed to open")
            images = None
        while True:
            if images is not None:
                if index:
                    break
                bgr = images[0]
            else:
                ok, bgr = capture.read()
                if not ok:
                    break
            if bgr is None:
                raise ValueError("Unreadable image")
            todo = [s for s in samples if s["frame_id"] == index]
            if todo:
                frame = Frame(
                    run,
                    "offline:" + run,
                    index,
                    time.perf_counter_ns(),
                    args.camera_key,
                    cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB),
                )
                depth = backend.infer(frame, camera)
                for s in todo:
                    uv = camera.pixel(*s["pixel"]) if camera else s["pixel"]
                    selection = Selection(
                        run,
                        frame.source_id,
                        index,
                        *uv,
                        s["sample_id"],
                        s.get("radius", 5),
                    )
                    m = measure_surface(depth, selection, camera)
                    save_sample(
                        output,
                        depth,
                        m,
                        s["sample_id"],
                        s["placement_id"],
                        s["pixel"],
                        asdict(camera) if camera else None,
                    )
                    attempted.add(s["sample_id"])
            index += 1
        # Missing frames remain rejected attempts, not silently excluded labels.
        with (output / "measurements.jsonl").open("a") as stream:
            for s in samples:
                if s["sample_id"] not in attempted:
                    stream.write(
                        json.dumps(
                            dict(
                                sample_id=s["sample_id"],
                                placement_id=s["placement_id"],
                                valid=False,
                                range_m=None,
                                reason="frame_not_in_recording",
                            )
                        )
                        + "\n"
                    )
        print(output / "measurements.jsonl")
    finally:
        if capture:
            capture.release()


def main():
    """CLI dispatch; scoring loads no model. Invalid inputs exit with an actionable error."""
    from .backend import WEIGHT_NAME

    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("calibrate")
    c.add_argument("--images", required=True)
    c.add_argument("--columns", type=int, required=True)
    c.add_argument("--rows", type=int, required=True)
    c.add_argument("--square-size", type=float, required=True)
    c.add_argument("--camera-key", required=True)
    c.add_argument("--output", required=True)
    c.set_defaults(func=calibrate)
    c = sub.add_parser("infer")
    src = c.add_mutually_exclusive_group(required=True)
    src.add_argument("--image")
    src.add_argument("--video")
    c.add_argument("--selections", required=True)
    c.add_argument("--source", default=".depth-models/source")
    c.add_argument("--checkpoint", default=".depth-models/" + WEIGHT_NAME)
    c.add_argument("--device", choices=["auto", "cpu", "mps", "cuda"], default="cpu")
    c.add_argument("--input-size", type=int, default=518)
    c.add_argument("--camera")
    c.add_argument("--camera-key", required=True)
    c.add_argument("--output", required=True)
    c.set_defaults(func=infer)
    c = sub.add_parser("score")
    c.add_argument("--measurements", required=True)
    c.add_argument("--truth", required=True)
    c.add_argument("--output", required=True)
    c.set_defaults(
        func=lambda a: print(
            json.dumps(
                score_files(a.measurements, a.truth, a.output)["summary"], indent=2
            )
        )
    )
    args = p.parse_args()
    try:
        if args.command == "calibrate" and (
            min(args.columns, args.rows) < 3
            or not np.isfinite(args.square_size)
            or args.square_size <= 0
        ):
            raise ValueError("Invalid checkerboard geometry")
        args.func(args)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        p.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
