"""Confirm packaged UI assets are served without exposing source files."""

from fastapi.testclient import TestClient

from peekabot.web.app import create_app


def test_assets():
    c = TestClient(create_app(run_clock=False))
    assert "Recovery map" in c.get("/").text
    assert c.get("/assets/map.js").status_code == 200
    assert c.get("/assets/style.css").status_code == 200
    assert c.get("/assets/../app.py").status_code == 404
