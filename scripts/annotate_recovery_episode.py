"""Write human ground truth to a separate sidecar, never to system decisions."""

import argparse
import json
from pathlib import Path
import time


def main():
    """Append a human outcome label linked by episode ID and frame range."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--system-log", required=True)
    parser.add_argument("--annotations", required=True)
    parser.add_argument("--start-frame", type=int, required=True)
    parser.add_argument("--end-frame", type=int, required=True)
    parser.add_argument("--outcome", required=True)
    parser.add_argument("--annotator", required=True)
    args = parser.parse_args()
    source, output = Path(args.system_log).resolve(), Path(args.annotations).resolve()
    if source == output:
        parser.error("Annotations must be separate from the system log")
    if args.start_frame < 0 or args.end_frame < args.start_frame:
        parser.error("Invalid annotation frame range")
    with source.open() as handle:
        episode_id = json.loads(next(handle))["episode_id"]
    output.parent.mkdir(parents=True, exist_ok=True)
    # Existing system event streams must never be used as annotation destinations.
    if output.exists():
        with output.open() as handle:
            for line in handle:
                if json.loads(line).get("schema") != "peekabot-ground-truth/1":
                    parser.error("Annotation destination contains non-annotation data")
    event = dict(schema="peekabot-ground-truth/1", episode_id=episode_id,
                 start_frame=args.start_frame, end_frame=args.end_frame,
                 outcome=args.outcome, annotator=args.annotator, annotated_unix_ns=time.time_ns())
    with output.open("a") as handle:
        handle.write(json.dumps(event) + "\n")


if __name__ == "__main__":
    main()
