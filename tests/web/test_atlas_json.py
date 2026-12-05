"""Strict worker serialization, including nested numerical diagnostics."""
import json
import numpy as np
import pytest
from peekabot.web.atlas_worker import json_scalar, write_json


def test_nested_numpy_scalars(tmp_path):
    data = {"measurement": {"map_index": [np.int64(1), np.int64(2)]},
            "diagnostics": {"accepted": np.bool_(True), "score": np.float32(.5)}}
    path = tmp_path / "belief.json"
    write_json(path, data)
    assert json.loads(path.read_text()) == {"measurement": {"map_index": [1, 2]},
        "diagnostics": {"accepted": True, "score": .5}}
    assert json.loads(json.dumps(data, default=json_scalar, allow_nan=False))["measurement"]["map_index"] == [1,2]
    with pytest.raises(TypeError):
        write_json(path, {"array": np.zeros(2)})
    with pytest.raises(ValueError):
        write_json(path, {"nonfinite": np.float32(np.nan)})
    assert json.loads(path.read_text())["measurement"]["map_index"] == [1,2]
