"""Synthetic contract tests; no claims about physical calibration or GPU inference."""
import json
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
        response=client.get("/active-perception")
        assert response.status_code==200
        assert "Active 3D perception" in response.text
        assert client.get("/assets/active_perception.js").status_code==200
        assert client.get("/api/v1/atlas/status").json()["stage"]=="idle"
        assert client.get("/api/v1/atlas/asset/../../secret").status_code==404
        assert client.post("/api/v1/atlas/action",json={"task":"track"}).status_code==409
