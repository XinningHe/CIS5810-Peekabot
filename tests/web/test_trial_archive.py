import json
import zipfile
from uuid import uuid4
from peekabot.web.trial_archive import trial_archive,clear_exported,diagnostics

def test_export_matching_trials_and_cleanup(tmp_path):
    scene,camera,other=map(str,(uuid4(),uuid4(),uuid4()))
    root=tmp_path/"scenes";folder=root/scene;folder.mkdir(parents=True)
    episodes=tmp_path/"episodes";episodes.mkdir()
    log=episodes/f"browser-{camera}.system.jsonl";log.write_bytes(b'{}\n')
    (folder/"voxels_demo.npz").write_bytes(b"map")
    for trial,run in [("a",camera),("b",other)]:
        (folder/f"trial-{trial}.json").write_text(json.dumps({"camera":{"source_id":"webcam:"+run}}))
        (folder/f"beliefs-{trial}.jsonl").write_bytes(b'{}\n')
    payload=b"video"
    h=dict(schema="peekabot-export/1",recordings=[dict(recording=1,scene_run=scene,camera_run=camera)],
        files=[dict(recording=1,kind="replay",ext="webm",size=len(payload))])
    src=tmp_path/"src";out=tmp_path/"out.zip"
    src.write_bytes(json.dumps(h).encode()+b"\n"+payload)
    entries=trial_archive(src,out,root,episodes)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert z.read("recording-0001/replay-0001.webm")==payload
        assert z.read("scene/"+scene+"/beliefs-a.jsonl")==b'{}\n'
        assert not any("beliefs-b" in n for n in z.namelist())
    log.write_bytes(b'{}\n{}\n')
    result=clear_exported(entries)
    assert result=={"removed":2,"retained":1}
    assert log.exists() and (folder/"voxels_demo.npz").exists() and (folder/"beliefs-b.jsonl").exists()

def test_diagnostics_over_old_limit(tmp_path):
    line=b'{"a":"'+b'x'*1024*1024+b'"}\n'
    with (tmp_path/"beliefs-large.jsonl").open("wb") as f:
        for _ in range(129):f.write(line)
        f.write(b"partial")
    output=tmp_path/"out.zip"
    diagnostics(output,tmp_path,"test")
    with zipfile.ZipFile(output) as z:
        assert z.getinfo("beliefs-large.jsonl").file_size==len(line)*129
        assert output.stat().st_size<2*1024*1024
