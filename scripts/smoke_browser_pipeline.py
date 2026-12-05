"""Isolated real camera/video + HTTP smoke; no automatic target enrollment.

This exercises actual model startup, acquisition, JPEG transport, metadata,
and Stop cleanup. It cannot establish selected-person identity accuracy or
physical recovery. Browser interaction has a separate synthetic-source test.
"""

import argparse
import json
import socket
import time
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def main():
    """Run an isolated loopback service and observe a bounded number of real frames."""
    import uvicorn

    from peekabot.web.app import create_app

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--camera", type=int, default=0)
    source.add_argument("--video")
    parser.add_argument(
        "--checkpoint", default=".venv-runtime/models/osnet_x0_25_msmt17.pth"
    )
    parser.add_argument("--device", choices=("auto", "cpu", "mps", "cuda"), default="cpu")
    parser.add_argument("--frames", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=120)
    args = parser.parse_args()
    if args.frames < 1 or args.timeout <= 0:
        parser.error("frames and timeout must be positive")
    server = uvicorn.Server(uvicorn.Config(create_app(), log_level="error"))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    thread = Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    active = None

    def call(path, body=None):
        """Use the exact browser REST contract; errors fail visibly."""
        request = Request(
            base + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urlopen(request, timeout=15) as response:
            return json.load(response)

    try:
        deadline = time.monotonic() + args.timeout
        while not server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("Isolated server failed to start")
            time.sleep(0.05)
        state = call("/api/v1/state")
        supplied_target = state["scene"]["target"]
        active = call(
            "/api/v1/pipeline/start",
            dict(
                epoch=state["epoch"],
                source="video" if args.video else "webcam",
                camera=args.camera,
                video_path=args.video or "",
                checkpoint=args.checkpoint,
                device=args.device,
            ),
        )
        seen = set()
        while len(seen) < args.frames:
            if time.monotonic() > deadline:
                raise RuntimeError("Timed out awaiting real pipeline frames")
            state = call("/api/v1/state")
            active = state
            info = state["pipeline"]
            if info["status"] in ("error", "ended", "stopped"):
                raise RuntimeError(
                    info.get("error")
                    or f"Source {info['status']} before smoke completed"
                )
            if info.get("frame_token") and info["frame_id"] not in seen:
                try:
                    with urlopen(
                        base
                        + f"/api/v1/pipeline/frames/{info['frame_token']}.jpg?run_id={info['run_id']}",
                        timeout=10,
                    ) as response:
                        assert response.read().startswith(b"\xff\xd8"), "Not a JPEG"
                except HTTPError as exc:
                    if exc.code == 404:
                        continue  # Exact frame expired: never substitute mismatched metadata.
                    raise
                assert state["scene"]["target"] == supplied_target
                assert state["target_id"] is None, "Smoke must not auto-select a person"
                assert info["detector_status"] == "OK", info["detector_status"]
                seen.add(info["frame_id"])
                print(
                    f"Real frame {info['frame_id']}: {info['image_size']}, detector OK, identity not enrolled",
                    flush=True,
                )
            time.sleep(0.05)
        stopped = call(
            "/api/v1/pipeline/stop",
            dict(epoch=active["epoch"], run_id=active["pipeline"]["run_id"]),
        )
        assert stopped["pipeline"]["status"] == "stopped", stopped["pipeline"]
        assert not stopped["ack_allowed"]
        active = None
        print(
            "PASS: real source -> models -> shared state/JPEG -> Stop; identity/recovery not validated"
        )
    finally:
        if active is not None:
            try:
                call(
                    "/api/v1/pipeline/stop",
                    dict(epoch=active["epoch"], run_id=active["pipeline"]["run_id"]),
                )
            except (OSError, KeyError):
                pass
        server.should_exit = True
        thread.join(8)
        sock.close()


if __name__ == "__main__":
    main()
