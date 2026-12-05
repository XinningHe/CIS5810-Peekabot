"""Synthetic contract tests; no claims about physical calibration or GPU inference."""
import json
import time
from types import SimpleNamespace
import numpy as np
import pytest
from fastapi.testclient import TestClient

from peekabot.web.app import create_app
from peekabot.web.atlas_workflow import AtlasWorkflow
from peekabot.web.atlas_worker import survey, tag_centers


class Live:
    alive=False

    def snapshot(self):
        return {}


def test_scene_stage_guards_and_load(tmp_path):
    live=Live()
    w=AtlasWorkflow(live,tmp_path)
    with pytest.raises(ValueError):
        w.action({"task":"scan","static_room":True})
    first=w.action({"task":"new"})["run"]
    assert w.status()["completed"]==[]
    with pytest.raises(ValueError,match="Calibrate"):
        w.action({"task":"scan","static_room":True})
    live.alive=True
    with pytest.raises(ValueError,match="Stop Peekabot"):
        w.action({"task":"calibrate","square_m":.025})
    live.alive=False
    second=w.action({"task":"new"})["run"]
    assert first!=second
    assert w.action({"task":"load","run":first})["run"]==first
    assert not w.status()["pose_current"]
    with pytest.raises(ValueError):
        w.action({"task":"load","run":"../outside"})


def test_survey_rejects_duplicate_tags(tmp_path):
    path=tmp_path/"survey.json"
    coords=[[0,0,0],[1,0,0],[0,1,0],[0,0,1],[1,1,0],[1,0,1],
            [0,1,1],[1,1,1],[.5,.5,.5]]
    rows=[dict(id=i,world_xyz_m=x) for i,x in enumerate(coords)]
    value=dict(fit=rows[:6],holdout=rows[6:])
    path.write_text(json.dumps(value))
    assert len(survey(path)["fit"])==6
    rows[8]["id"]=0
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError,match="Unique"):
        survey(path)


def test_preview_scan_passes_no_calibration_and_keeps_partial_capture(tmp_path, monkeypatch):
    workflow = AtlasWorkflow(Live(), tmp_path)
    workflow.action({"task": "new"})
    with pytest.raises(ValueError, match="empty"):
        workflow.action({"task": "scan", "preview": True})
    scan = workflow.folder / "scan"
    scan.mkdir()
    (scan / "keyframe_0000.png").write_bytes(b"partial")
    launched = []
    monkeypatch.setattr(workflow, "_interpreter", lambda kind: "atlas-python")
    monkeypatch.setattr(workflow, "_launch", lambda stage, commands: launched.extend(commands))

    workflow.action({"task": "scan", "preview": True, "static_room": True, "camera": 1})

    assert workflow.camera == 1
    assert launched[0][:3] == ["atlas-python", "-m", "atlas.perception.capture"]
    assert "--calibration" not in launched[0]
    assert "webcam:1" in launched[0]
    assert len(list((workflow.folder / "partial-scans").glob("*/keyframe_0000.png"))) == 1
    with pytest.raises(ValueError, match="Validate metric map"):
        workflow.action({"task": "localize"})


def test_simulation_uses_only_current_atlas_candidate(tmp_path, monkeypatch):
    workflow = AtlasWorkflow(Live(), tmp_path)
    workflow.action({"task": "new"})
    workflow.stage = "track"
    workflow.thread = SimpleNamespace(is_alive=lambda: True)
    workflow.pose_run = "webcam-run"
    monkeypatch.setattr(workflow, "_current_pose", lambda: True)
    workflow.action(dict(task="plan", robot_xy=[0, 0], robot_yaw=0))
    settings = workflow._read("plan.json")
    candidate = dict(path_xy=[[0, 0], [0.15, 0]], yaw_rad=0., arrival_s=.25, score=.5)
    now = time.perf_counter_ns()
    belief = dict(time_ns=now, plan_time_ns=now, candidates=[candidate],
                  search_deadline_ns=now+1_000_000_000,
                  simulated_robot=dict(xy=[0, 0], yaw_rad=0., state="ready"),
                  robot_settings_revision=settings["revision"])
    workflow._json("belief.json", belief)

    # A fresh plan can still be infeasible by the time execution begins.
    workflow._json("belief.json", dict(belief, search_deadline_ns=now+100_000_000))
    with pytest.raises(ValueError, match="search deadline"):
        workflow.action(dict(task="simulate"))
    workflow._json("belief.json", dict(belief, candidates=[dict(candidate, score=0.)]))
    with pytest.raises(ValueError, match="search deadline"):
        workflow.action(dict(task="simulate"))
    workflow._json("belief.json", belief)
    workflow.action(dict(task="simulate", candidate=dict(path_xy=[[10, 10]], yaw_rad=1.)))

    execution = workflow._read("plan.json")["execution"]
    assert execution["candidate"] == candidate
    with pytest.raises(ValueError, match="already running"):
        workflow.action(dict(task="simulate"))
    workflow.action(dict(task="plan", robot_xy=[1, 1], robot_yaw=0))
    with pytest.raises(ValueError, match="fresh reachable"):
        workflow.action(dict(task="simulate"))


def test_marker_center_from_synthetic_image():
    cv2=pytest.importorskip("cv2")
    if not hasattr(cv2,"aruco"):
        pytest.skip("OpenCV ArUco unavailable")
    dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    img=np.full((400,400),255,np.uint8)
    img[100:300,100:300]=cv2.aruco.generateImageMarker(dictionary,7,200)
    result=tag_centers(cv2.cvtColor(img,cv2.COLOR_GRAY2RGB))
    assert 7 in result
    assert np.linalg.norm(result[7][0]-[199.5,199.5])<2


def test_workstation_served_without_atlas_or_models():
    with TestClient(create_app(run_clock=False)) as client:
        for alias in ("/", "/active-perception"):
            response=client.get(alias, follow_redirects=False)
            assert response.status_code==307
            assert response.headers["location"]=="/peekabot"
        assert client.get("/assets/active_perception.js").status_code==404
        studio = client.get("/peekabot")
        assert studio.status_code == 200
        assert "<title>Peekabot</title>" in studio.text
        assert 'id="raw-live"' in studio.text
        assert 'id="world"' in studio.text
        assert 'id="source-world"' in studio.text
        assert 'src="/assets/studio/main.js"' in studio.text
        assert 'href="/active-perception"' not in studio.text
        assert client.get("/assets/studio/main.js").status_code == 200
        assert client.get("/api/v1/atlas/status").json()["stage"]=="idle"
        assert client.get("/api/v1/atlas/asset/../../secret").status_code==404
        assert client.post("/api/v1/atlas/action",json={"task":"track"}).status_code==409


def test_refresh_preview_preserves_geometry_stages(tmp_path, monkeypatch):
    workflow = AtlasWorkflow(Live(), tmp_path)
    workflow.action({"task": "new"})
    with pytest.raises(ValueError, match="Complete reconstruction"):
        workflow.action({"task": "refresh_preview"})
    workflow.completed.update({"scan", "reconstruct"})
    (workflow.folder / "raw.npz").write_bytes(b"existing geometry")
    launched = []
    monkeypatch.setattr(workflow, "_interpreter", lambda kind: "atlas-python")
    monkeypatch.setattr(workflow, "_launch", lambda stage, commands: launched.append((stage, commands)))
    workflow.action({"task": "refresh_preview"})
    assert launched[-1] == ("refresh_preview", [["atlas-python", workflow.worker, "preview",
                                                str(workflow.folder), "--raw-preview"]])
    assert workflow.completed == {"scan", "reconstruct"}
    assert (workflow.folder / "raw.npz").read_bytes() == b"existing geometry"
    workflow.completed.add("align")
    workflow.action({"task": "refresh_preview"})
    assert "--raw-preview" not in launched[-1][1][0]
    workflow.live.alive = True
    with pytest.raises(ValueError, match="Stop Peekabot"):
        workflow.action({"task": "refresh_preview"})


def test_cloud_revision_changes_on_atomic_replacement(tmp_path):
    workflow = AtlasWorkflow(Live(), tmp_path)
    workflow.action({"task": "new"})
    assert workflow.status()["cloud_revision"] is None
    workflow._json("cloud.json", {"points": []})
    first = workflow.status()["cloud_revision"]
    workflow._json("cloud.json", {"points": [[1, 2, 3]]})
    assert workflow.status()["cloud_revision"] != first


def test_live_scan_preview_only_during_capture(tmp_path):
    workflow = AtlasWorkflow(Live(), tmp_path)
    workflow.action({"task": "new"})
    folder = workflow.folder / "scan"
    folder.mkdir()
    image = folder / "live.jpg"
    image.write_bytes(b"preview")
    assert workflow.status()["scan_live_revision"] is None
    with pytest.raises(ValueError, match="unavailable"):
        workflow.asset("scan_live")
    workflow.stage = "scan"
    workflow.thread = SimpleNamespace(is_alive=lambda: True)
    assert workflow.status()["scan_live_revision"] is not None
    assert workflow.asset("scan_live") == image
    workflow.thread = None
    assert workflow.status()["scan_live_revision"] is None


def test_import_video_is_separate_from_webcam_calibration(tmp_path, monkeypatch):
    workflow = AtlasWorkflow(Live(), tmp_path / "runs")
    run = workflow.action({"task": "new"})["run"]
    workflow.camera = 2
    workflow.completed.add("calibrate")
    workflow._json("calibration.json", {"camera_key": "webcam:2"})
    monkeypatch.setattr(workflow, "_interpreter", lambda kind: "atlas-python")
    calls = []
    monkeypatch.setattr(workflow, "_launch", lambda stage, commands: calls.append((stage, commands)))
    path = tmp_path / "phone.mov"
    path.write_bytes(b"test")
    with pytest.raises(ValueError, match="Scene changed"):
        workflow.import_video("wrong", path, 12)
    assert path.exists()
    workflow.import_video(run, path, 12)
    stage, commands = calls[-1]
    cmd = commands[0]
    assert stage == "scan" and "atlas.perception.video_scan" in cmd
    assert "--calibration" not in cmd and "--camera" not in cmd
    assert cmd[cmd.index("--camera-key")+1].startswith("video:")
    assert workflow.camera == 2
    assert workflow.scan_source == "video"
    assert workflow.completed == {"calibrate"}
    assert workflow._read("session.json")["scan_source"] == "video"
    assert not path.exists()
    assert len(list((workflow.folder/"imported-videos").glob("*.mov"))) == 1
    # Neither existing scan geometry nor imported scene geometry may be
    # overwritten by a legacy video import.
    for completed_stage in ("scan", "import_scene"):
        workflow.completed = {"calibrate", completed_stage}
        with pytest.raises(ValueError, match="already has geometry"):
            workflow.validate_video_import(run)


def test_video_import_route_rejects_invalid_requests(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with TestClient(create_app(run_clock=False)) as client:
        run = client.post("/api/v1/atlas/action", json={"task":"new"}).json()["run"]
        endpoint = "/api/v1/atlas/import-video"
        params = dict(run=run, extension="mov", keyframes=12, static_room=True)
        assert client.post(endpoint, params=dict(params, extension="exe"), content=b"x").status_code == 415
        assert client.post(endpoint, params=dict(params, static_room=False), content=b"x").status_code == 409
        assert client.post(endpoint, params=params, content=b"", headers={"content-length":"536870913"}).status_code == 413
        assert client.post(endpoint, params=dict(params,run="bad"), content=b"x").status_code == 409


def test_reconstruction_view_budget_is_forwarded_without_rescan(tmp_path, monkeypatch):
    workflow=AtlasWorkflow(Live(),tmp_path)
    workflow.action({"task":"new"})
    workflow.completed.add("scan")
    scan=workflow.folder/"scan"
    scan.mkdir()
    manifest=scan/"scan.json"
    manifest.write_text('{"keyframes":[]}')
    monkeypatch.setattr(workflow,"_interpreter",lambda kind:"atlas-python")
    monkeypatch.setattr(workflow,"_reconstruction_config",
                        lambda:("map-python","source","model","revision"))
    launched=[]
    monkeypatch.setattr(workflow,"_launch",lambda stage,commands:launched.append((stage,commands)))
    for invalid in (2,25,6.0,True,"6"):
        with pytest.raises(ValueError,match="view limit"):
            workflow.action({"task":"reconstruct","max_views":invalid})
    assert not launched
    workflow.action({"task":"reconstruct","max_views":6})
    cmd=launched[-1][1][0]
    assert cmd[cmd.index("--max-views")+1]=="6"
    assert manifest.read_text()=='{"keyframes":[]}'
    assert workflow.completed=={"scan"}
    workflow.action({"task":"reconstruct"})
    assert "--max-views" not in launched[-1][1][0]


def test_estimated_pose_stays_bound_through_temporary_stale_frame(tmp_path):
    from peekabot.web.atlas_workflow import AtlasWorkflow
    class Fake:
        def __init__(self):
            self.p = dict(status="running",run_id="r",atlas_pose_generation=1,stationary=True,frame_stale=True)
        def snapshot(self):
            return {"pipeline":self.p}
    live=Fake()
    w=AtlasWorkflow(live,tmp_path)
    w.completed={"import_scene","localize"}
    w.pose_run,w.pose_generation="r",1
    assert not w._current_pose()
    assert w._tracking_pose_bound()
    live.p["stationary"]=False
    assert not w._tracking_pose_bound()


def test_diagnostic_bundle_exact_map_and_complete_lines(tmp_path):
    import io
    import zipfile
    w=AtlasWorkflow(Live(),tmp_path)
    run=w.action({"task":"new"})["run"]
    (w.folder/"voxels_demo.npz").write_bytes(b"exact voxel bytes")
    (w.folder/"beliefs-test.jsonl").write_bytes(b'{"frame_id":1}\n{"partial":')
    (w.folder/"trial-test.json").write_text('{"trial_id":"test"}')
    (w.folder/"unrelated.txt").write_text("not exported")
    name,content=w.diagnostic_bundle(run)
    assert name.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        assert z.read("voxels_demo.npz")==b"exact voxel bytes"
        assert z.read("beliefs-test.jsonl")==b'{"frame_id":1}\n'
        assert "trial-test.json" in z.namelist()
        assert "unrelated.txt" not in z.namelist()
        assert json.loads(z.read("bundle.json"))["included_trials"]==1
    with pytest.raises(ValueError,match="Scene changed"):
        w.diagnostic_bundle("../outside")
