from types import SimpleNamespace
import numpy as np
from peekabot.web.atlas_preview import sample_indices, camera_frustum, build_preview


def test_sampling_balanced_and_deterministic():
    mask = np.ones((3, 20, 20), bool)
    mask[0] = False
    mask[0, 0, :3] = True
    v, p, q = sample_indices(mask, 101)
    assert q.tolist() == [3, 49, 49]
    assert len(v) == 101 and len(set(zip(v, p))) == 101
    assert mask.reshape(3, -1)[v, p].all()
    assert set(v[:3]) == {0, 1, 2}
    assert np.array_equal(p, sample_indices(mask, 101)[1])
    assert len(sample_indices(mask, 5000)[0]) == 803


def test_frustum_world_transform():
    K = np.array([[2., 0, 1], [0, 2., 1], [0, 0, 1]])
    T = np.eye(4)
    T[:3, 3] = [4, 5, 6]
    assert np.allclose(camera_frustum(K, T, 3, 3, 2), [[3,4,8],[5,4,8],[5,6,8],[3,6,8]])
    assert camera_frustum(np.zeros((3,3)), T, 3, 3, 2) is None


def test_preview_does_not_certify_or_modify_geometry():
    n, h, w = 3, 8, 10
    xyz = np.ones((n,h,w,3), np.float32)
    before = xyz.copy()
    rgb = np.zeros_like(xyz, dtype=np.uint8)
    rgb[1,:,:,0] = 220
    b = SimpleNamespace(xyz=xyz, rgb=rgb, valid=np.ones((n,h,w),bool),
                        confidence=np.ones((n,h,w)), K=np.repeat(np.eye(3)[None],n,0),
                        T_WC=np.repeat(np.eye(4)[None],n,0), meta={})
    out = build_preview(b)
    assert len(out['points']) == 240
    assert len(out['frames']) == 3
    assert out['frames'][1]['image'].startswith('data:image/jpeg;base64,')
    assert out['reconstruction']['relative_camera_span'] == 0
    assert out['reconstruction']['input_rgb_verified'] is False
    assert len(out['reconstruction']['warnings']) == 2
    assert 'metric' not in out and np.array_equal(xyz, before)
    b.meta['input_rgb_verified'] = True
    assert build_preview(b)['reconstruction']['input_rgb_verified'] is True
