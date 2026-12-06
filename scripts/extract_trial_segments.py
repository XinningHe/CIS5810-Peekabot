"""Extract labeled scenario evidence from a trial ZIP, optionally cut replay clips."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile


def rows(archive, name):
    with archive.open(name) as source:
        for line in source:
            if line.strip():
                yield json.loads(line)


def export_segments(archive_path, output, label=None, clips=False):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    if clips and not shutil.which("ffmpeg"):
        raise ValueError("--clips requires ffmpeg on PATH")
    count = 0
    with zipfile.ZipFile(archive_path) as archive, tempfile.TemporaryDirectory() as temp:
        names = archive.namelist()
        bundle = json.loads(archive.read("bundle.json"))
        records = {r["recording"]: r for r in bundle["recordings"]}
        for index in names:
            if not re.fullmatch(r"recording-\d+/segments-\d+\.json", index):
                continue
            data = json.loads(archive.read(index))
            recording = data["recording"]
            record = records[recording]
            prefix = f"recording-{recording:04d}/"
            camera = record.get("camera_run")
            scene = record.get("scene_run")
            inference = f"inference/browser-{camera}.system.jsonl"
            episode_ids = set()
            if inference in names:
                for row in rows(archive, inference):
                    if row.get("kind") == "configuration":
                        episode_ids.add(row.get("episode_id"))
                        break
            ui = [n for n in names if n.startswith(prefix+"ui-") and n.endswith(".jsonl")]
            beliefs = [n for n in names if n.startswith(f"scene/{scene}/beliefs-") and n.endswith(".jsonl")]
            replays = [n for n in names if n.startswith(prefix+"replay-") and n.endswith((".webm",".mp4"))]
            for segment in data["segments"]:
                scenario = segment["label"]
                if label and scenario != label:
                    continue
                if not segment.get("complete") or not segment.get("end"):
                    continue
                start,end = segment["start"],segment["end"]
                if start["camera_run"] != camera or end["camera_run"] != camera:
                    continue
                if not re.fullmatch(r"[a-z_]+", scenario):
                    raise ValueError("Invalid scenario label")
                sid = int(segment["id"])
                folder = output / f"recording-{recording:04d}-{sid:03d}-{scenario}"
                folder.mkdir(exist_ok=False)
                (folder/"segment.json").write_text(json.dumps(segment, indent=2))
                lo,hi = start["capture_ns"],end["capture_ns"]
                lo_ms,hi_ms = start["replay_s"]*1000,end["replay_s"]*1000
                def write(name, sources, predicate):
                    with (folder/name).open("w",encoding="utf-8") as dst:
                        for source in sources:
                            for row in rows(archive,source):
                                if predicate(row):
                                    dst.write(json.dumps(row)+"\n")
                def between(value):
                    return isinstance(value,(int,float)) and lo<=value<=hi
                write("ui.jsonl",ui,lambda row:lo_ms<=row.get("elapsed_ms",-1)<=hi_ms)
                write("inference.jsonl",[inference] if inference in names else [],
                      lambda row:between(row.get("t_capture_ns")) or
                      (row.get("kind")=="manual_recovery" and between(row.get("logged_monotonic_ns"))))
                write("beliefs.jsonl",beliefs,lambda row:row.get("episode_id") in episode_ids and between(row.get("time_ns")))
                if clips and len(replays)==1 and end["replay_s"]>start["replay_s"]:
                    replay=replays[0]
                    local=Path(temp)/f"recording-{recording}{Path(replay).suffix}"
                    if not local.exists():
                        with archive.open(replay) as src, local.open("wb") as dst:
                            shutil.copyfileobj(src,dst)
                    subprocess.run(["ffmpeg","-nostdin","-v","error","-ss",str(start["replay_s"]),
                                    "-i",str(local),"-t",str(end["replay_s"]-start["replay_s"]),
                                    "-an","-c:v","libx264","-pix_fmt","yuv420p",str(folder/"replay.mp4")],check=True)
                count+=1
    return count


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--label")
    parser.add_argument("--clips",action="store_true")
    args=parser.parse_args()
    print(f"Extracted {export_segments(args.zip,args.output,args.label,args.clips)} complete segments")
