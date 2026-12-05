"""Data-only external scene contract and atomic adoption tests."""
from io import BytesIO
import json
from zipfile import ZipFile
import numpy as np
import pytest

from peekabot.web.external_scene import prepare_scene, display_geometry, ESTIMATED, SCHEMA
from peekabot.web.atlas_workflow import AtlasWorkflow


def package(path, *, mismatch=False, nonfinite=False, certified=False):
    meta = dict(schema=SCHEMA, map_id="source", metric_status=ESTIMATED,
                physical_safety_validated=certified)
    vm = dict(schema="atlas-voxels/1", source_map_id="source", demo_only=True,
              metric_status=ESTIMATED, physical_safety_validated=False)
    points = np.ones((4,3), np.float32)
    if nonfinite:
        points[0,0] = np.nan
    a, b = BytesIO(), BytesIO()
    np.savez(a, xyz=points, rgb=np.zeros((4,3), np.uint8),
             T_WC_est=np.eye(4)[None], meta=json.dumps(meta))
    np.savez(b, state=np.ones((4,4,4), np.uint8), origin=np.zeros(3),
             resolution=.1, map_id="other" if mismatch else "source", meta=json.dumps(vm))
    with ZipFile(path, "w") as z:
        z.writestr("peekabot_demo_scene/scene_external.npz", a.getvalue())
        z.writestr("peekabot_demo_scene/voxels_demo.npz", b.getvalue())
        z.writestr("../ignored.txt", "never extracted")


class Live:
    alive = False
    def snapshot(self):
        return {}


def test_import_and_reload(tmp_path):
    archive = tmp_path/"room.zip"
    package(archive)
    staged = tmp_path/"staged"
    staged.mkdir()
    prepare_scene(archive, staged)
    w = AtlasWorkflow(Live(), tmp_path/"runs")
    w.root.mkdir()
    first = w.action({"task":"new"})["run"]
    s = w.adopt_scene_import(first, staged)
    assert s["completed"] == ["import_scene"] and not s["pose_current"]
    assert (w.root/first/"session.json").exists()
    cloud = json.loads(w.asset("cloud").read_text())
    assert cloud["demo"] and not cloud["metric"]
    with np.load(w.folder/"voxels_demo.npz", allow_pickle=False) as v:
        assert v["map_id"].item() == cloud["map_id"]
    assert not (tmp_path/"ignored.txt").exists()
    with pytest.raises(ValueError, match="read-only"):
        w.action({"task":"track"})
    with pytest.raises(ValueError, match="changed"):
        w.validate_scene_import(first)
    assert w.action({"task":"load","run":s["run"]})["completed"] == ["import_scene"]


@pytest.mark.parametrize("kwargs", [{"mismatch":True},{"nonfinite":True},{"certified":True}])
def test_reject_invalid_scene(tmp_path, kwargs):
    archive = tmp_path/"room.zip"
    package(archive, **kwargs)
    with pytest.raises(ValueError):
        prepare_scene(archive, tmp_path)
    assert not (tmp_path/"cloud.json").exists()


def test_reject_non_zip(tmp_path):
    archive = tmp_path/"bad.zip"
    archive.write_bytes(b"not zip")
    with pytest.raises(ValueError):
        prepare_scene(archive, tmp_path)


def test_simplified_display_keeps_occupied_only():
    state=np.zeros((8,8,8),np.uint8)
    state[1,1,1]=2
    state[6,6,6]=2
    state[2,2,2]=1
    before=state.copy()
    g=display_geometry(state,np.zeros(3),.1)
    assert g["cells"]==[[0,0,0],[3,3,3]]
    assert g["resolution"]==pytest.approx(.2)
    assert np.array_equal(state,before)
    assert len(display_geometry(np.full((30,30,30),2,np.uint8),np.zeros(3),.1)["cells"])<=2500


def test_demo_pose_rotation_and_estimated_provenance():
    from peekabot.web.demo_pose import build_demo_pose
    kwargs=dict(map_id="m",run_id="r",image_size=[640,480],
        origin=[-2,-2,-.1],shape=[40,40,30],resolution=.1)
    placement=dict(x=0.,y=0.,height=1.,yaw_deg=90.,pitch_deg=20.,hfov_deg=75.)
    pose=build_demo_pose(placement=placement,**kwargs)
    R=np.asarray(pose["T_WC"])[:3,:3]
    assert np.allclose(R.T@R,np.eye(3)) and np.linalg.det(R)==pytest.approx(1.)
    assert R[:,2]==pytest.approx([0,np.cos(np.deg2rad(20)),-np.sin(np.deg2rad(20))])
    assert pose["source_id"]=="webcam:r" and pose["pose_kind"]=="operator_assumed_stationary"
    assert pose["physical_safety_validated"] is False
    with pytest.raises(ValueError,match="outside"):
        build_demo_pose(placement=dict(placement,x=20),**kwargs)
    with pytest.raises(ValueError,match="Invalid camera"):
        build_demo_pose(placement=dict(placement,height=float("nan")),**kwargs)
