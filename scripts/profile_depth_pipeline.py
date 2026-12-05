"""Actual native Mac session replay: compare identical video with depth off/on.

Run each policy in a fresh process for comparable process peak RSS. This does
not enroll a person, so it measures detection/unselected-identity pipeline
contention, not full selected-person verification performance or accuracy.
"""

import argparse
import json
import platform
import resource
import time
from pathlib import Path
from uuid import uuid4

import numpy as np

from peekabot.recovery.video import load_scene
from peekabot.web.pipeline import PipelineConfig, PipelineSession


def main():
    """Replay a saved clip through actual models/worker and write measured diagnostics.

    No extra VideoCapture or simulated outputs. Source timestamps are host decode
    time; queued frame drops belong only to depth, not inferred sensor drops.
    Input/model identities and device/precision accompany latency and throughput.
    """
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--video", required=True)
    p.add_argument("--depth", action="store_true")
    p.add_argument("--device", choices=["cpu", "mps", "cuda"], default="cpu")
    p.add_argument(
        "--checkpoint", default=".venv-runtime/models/osnet_x0_25_msmt17.pth"
    )
    p.add_argument("--output", required=True)
    p.add_argument("--timeout", type=float, default=180)
    a = p.parse_args()
    directory = Path("depth_runs") / ("profile-" + str(uuid4()))
    session = PipelineSession(episode_dir=directory)
    session.start(
        PipelineConfig(
            load_scene("configs/recovery_demo.json"),
            source="video",
            video_path=a.video,
            checkpoint=a.checkpoint,
            device="cpu",
        )
    )
    started = time.monotonic()
    enabled = False
    last = None
    try:
        while time.monotonic() - started < a.timeout:
            state = session.snapshot()
            info = state["pipeline"]
            last = info
            if (
                a.depth
                and not enabled
                and info["status"] == "running"
                and info.get("frame_token")
            ):
                session.configure_depth(
                    info["run_id"],
                    state["epoch"],
                    True,
                    ".depth-models/source",
                    ".depth-models/depth_anything_v2_metric_hypersim_vits.pth",
                    a.device,
                    "",
                    "",
                    2.0,
                    518,
                )
                enabled = True
            if info["status"] in ("ended", "error", "stopped"):
                break
            time.sleep(0.01)
        else:
            raise RuntimeError("Replay timeout")
        if last["status"] == "error":
            raise RuntimeError(last.get("error"))
        session.stop(timeout=10)
        data = [json.loads(line) for line in session.log.path.read_text().splitlines()]
        stamps = [e["t_capture_ns"] for e in data if e["kind"] == "capture"]
        gaps = np.diff(stamps) / 1e6
        d = session._depth.snapshot() if session._depth else {}
        stats = {}
        for key, values in d.get("performance", {}).items():
            stats[key] = (
                dict(
                    median=float(np.median(values)),
                    p95=float(np.quantile(values, 0.95)),
                )
                if values
                else None
            )
        if a.depth and (d.get("error") or not d.get("completed")):
            raise RuntimeError("No actual depth results: " + str(d))
        from peekabot.depth.backend import MODEL_ID, WEIGHT_SHA256, checkpoint_hash

        report = dict(
            video=str(Path(a.video).resolve()),
            video_sha256=checkpoint_hash(a.video),
            depth_enabled=a.depth,
            depth_model_id=MODEL_ID if a.depth else None,
            depth_checkpoint_sha256=WEIGHT_SHA256 if a.depth else None,
            depth_device=a.device if a.depth else None,
            precision="float32",
            model_input_size=518,
            source_dimensions=last.get("image_size"),
            processed_frames=len(stamps),
            tracking_throughput_fps=(len(stamps) - 1) / ((stamps[-1] - stamps[0]) / 1e9)
            if len(stamps) > 1
            else None,
            observation_gap_ms=dict(
                median=float(np.median(gaps)), p95=float(np.quantile(gaps, 0.95))
            )
            if len(gaps)
            else None,
            depth_updates=d.get("completed", 0),
            depth_dropped=d.get("dropped", 0),
            depth_update_hz=d.get("completed", 0) / ((stamps[-1] - stamps[0]) / 1e9)
            if len(stamps) > 1
            else 0,
            depth_timing=stats,
            peak_process_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            / (1024**2 if platform.system() == "Darwin" else 1024),
            episode_log=str(session.log.path),
            limitation="Real static-image replay; no target enrolled. Not identity accuracy, selected-person throughput or physical distance validation.",
        )
        out = Path(a.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        print(json.dumps(report, indent=2))
    finally:
        session.stop(timeout=5)


if __name__ == "__main__":
    main()
