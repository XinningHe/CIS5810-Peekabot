"""Benchmark the actual workstation models on a local video without saving images."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import platform
import resource
from time import perf_counter_ns

import cv2
import numpy as np
import torch
import torchvision

from peekabot.depth.backend import MetricBackend
from peekabot.depth.contracts import Frame
from peekabot.identity import IdentityFrame, TrackObservation
from peekabot.identity.crop import extract_person_crop
from peekabot.recovery import Scene
from peekabot.web.pipeline import PipelineConfig, RealPipelineRuntime


def ms_since(start):
    return (perf_counter_ns() - start) / 1_000_000


def watch_model(model):
    seen = {}

    def inspect(module, args):
        seen.update(parameters=str(next(module.parameters()).device), input=str(args[0].device))

    model.register_forward_pre_hook(inspect)
    return seen


def infer_depth(backend, frame):
    start = perf_counter_ns()
    result = backend.infer(frame)
    return ms_since(start), float(result.valid.mean())


def summarize(rows, keys):
    summary = {}
    for key in keys:
        values = [row[key] for row in rows if row[key] is not None]
        if values:
            summary[key] = dict(
                count=len(values),
                p50=float(np.median(values)),
                p95=float(np.percentile(values, 95)),
            )
    return summary


def benchmark(args):
    start = perf_counter_ns()
    config = PipelineConfig(Scene(), source="video", video_path=args.video, device=args.device)
    runtime = RealPipelineRuntime(config)
    try:
        depth = None if args.mode == "tracking" else MetricBackend(
            device=args.device, input_size=args.depth_size
        )
        devices = {
            "yolo": watch_model(runtime.detector._model.predictor.model.model),
            "osnet": watch_model(runtime.verifier.backend._extractor.model),
        }
        if depth is not None:
            devices["depth"] = watch_model(depth.model)
        startup_ms = ms_since(start)
        rows = []
        runtime.capture.set(cv2.CAP_PROP_POS_FRAMES, args.first_frame)
        with ThreadPoolExecutor(max_workers=1) as executor:
            for index in range(args.frames + args.warmup):
                start = perf_counter_ns()
                frame_id = args.first_frame + index * args.stride
                if index:
                    for _ in range(args.stride - 1):
                        if not runtime.capture.grab():
                            raise RuntimeError(f"Video ended before frame {frame_id}")
                bgr = runtime.read()
                if bgr is None:
                    raise RuntimeError(f"Could not decode video frame {frame_id}")
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                decoded_ms = ms_since(start)
                captured = perf_counter_ns()
                identity_frame = IdentityFrame("benchmark", frame_id, captured, rgb)
                depth_frame = None if depth is None else Frame(
                    "benchmark", "benchmark", frame_id, captured, "recording", rgb
                )
                future = None
                if args.mode == "concurrent":
                    future = executor.submit(infer_depth, depth, depth_frame)

                live_start = perf_counter_ns()
                detection, tracks = runtime.observations(identity_frame)
                if detection.status.value == "ERROR":
                    raise RuntimeError(detection.error_message)
                crops = []
                for track in tracks or ():
                    crop = extract_person_crop(
                        identity_frame, TrackObservation.from_mapping(track), runtime.verifier.config.crop
                    )
                    if crop is not None:
                        crops.append(crop.rgb)
                osnet_ms = None
                if crops:
                    embed_start = perf_counter_ns()
                    runtime.verifier.backend.embed(crops)
                    osnet_ms = ms_since(embed_start)
                tracking_ms = ms_since(live_start)

                depth_ms = valid_depth_fraction = None
                if future is not None:
                    depth_ms, valid_depth_fraction = future.result()
                elif depth is not None:
                    depth_ms, valid_depth_fraction = infer_depth(depth, depth_frame)
                row = dict(
                    frame_id=frame_id, decode_ms=decoded_ms, yolo_ms=detection.total_ms,
                    yolo_model_ms=detection.inference_ms, osnet_ms=osnet_ms,
                    depth_ms=depth_ms, tracking_ms=tracking_ms, frame_ms=ms_since(start),
                    detector_status=detection.status.value, detections=len(detection.detections),
                    tracks=len(tracks or ()), crops=len(crops), valid_depth_fraction=valid_depth_fraction,
                )
                if args.device == "mps":
                    row["mps_tensor_bytes"] = torch.mps.current_allocated_memory()
                    row["mps_driver_bytes"] = torch.mps.driver_allocated_memory()
                if index >= args.warmup:
                    rows.append(row)
        return dict(
            source="recorded_video", mode=args.mode, device=args.device,
            width=int(runtime.capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            height=int(runtime.capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            video_fps=runtime.fps, stride=args.stride, warmup_frames=args.warmup,
            platform=platform.platform(), torch=torch.__version__, torchvision=torchvision.__version__,
            torch_cpu_threads=torch.get_num_threads(), mps_fallback=os.environ.get("PYTORCH_ENABLE_MPS_FALLBACK"),
            depth_input_size=None if depth is None else depth.input_size,
            camera_calibration=None, startup_ms=startup_ms,
            model_tensor_devices=devices, model_provenance=runtime.metadata,
            peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            * (1 if platform.system() == "Darwin" else 1024),
            completed_fps=len(rows) * 1000 / sum(row["frame_ms"] for row in rows),
            timing=summarize(rows, ("decode_ms", "yolo_ms", "yolo_model_ms", "osnet_ms", "depth_ms", "tracking_ms", "frame_ms")),
            frames=rows,
        )
    finally:
        runtime.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--device", choices=("cpu", "mps", "cuda"), required=True)
    parser.add_argument("--mode", choices=("tracking", "serial", "concurrent"), required=True)
    parser.add_argument("--first-frame", type=int, default=0)
    parser.add_argument("--frames", type=int, default=20)
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--depth-size", type=int, default=364)
    args = parser.parse_args()
    if min(args.frames, args.stride) < 1 or min(args.first_frame, args.warmup) < 0:
        parser.error("frames and stride must be positive, first-frame and warmup nonnegative")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as output:
        try:
            result = benchmark(args)
        except Exception as exc:
            json.dump(dict(device=args.device, mode=args.mode, error=repr(exc)), output, indent=2)
            raise
        json.dump(result, output, indent=2, allow_nan=False)
        output.write("\n")


if __name__ == "__main__":
    main()
