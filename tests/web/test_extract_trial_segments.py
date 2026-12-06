import importlib.util
import json
from pathlib import Path
import zipfile

spec=importlib.util.spec_from_file_location("extract",Path(__file__).resolve().parents[2]/"scripts/extract_trial_segments.py")
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_extract_segments_preserves_camera_and_time_scope(tmp_path):
    archive=tmp_path/"trial.zip"
    def lines(rows):
        return "".join(json.dumps(r)+"\n" for r in rows)
    with zipfile.ZipFile(archive,"w") as z:
        z.writestr("bundle.json",json.dumps({"recordings":[{"recording":1,"camera_run":"c","scene_run":"s"}]}))
        anchor={"camera_run":"c","capture_ns":100,"replay_s":1}
        end={**anchor,"capture_ns":200,"replay_s":2}
        z.writestr("recording-0001/segments-0001.json",json.dumps({"recording":1,"segments":[
            {"id":1,"label":"distractor","start":anchor,"end":end,"complete":True},
            {"id":2,"label":"distractor","start":anchor,"end":end,"complete":False}]}))
        z.writestr("recording-0001/ui-0002.jsonl",lines([{"elapsed_ms":500},{"elapsed_ms":1500}]))
        z.writestr("inference/browser-c.system.jsonl",lines([{"kind":"configuration","episode_id":"e"},{"t_capture_ns":150},{"t_capture_ns":300}]))
        z.writestr("scene/s/beliefs-1.jsonl",lines([{"episode_id":"e","time_ns":150},{"episode_id":"other","time_ns":150},{"episode_id":"e","time_ns":300}]))
    output=tmp_path/"out"
    assert module.export_segments(archive,output)==1
    folder=output/"recording-0001-001-distractor"
    assert len((folder/"ui.jsonl").read_text().splitlines())==1
    assert len((folder/"inference.jsonl").read_text().splitlines())==1
    assert len((folder/"beliefs.jsonl").read_text().splitlines())==1
