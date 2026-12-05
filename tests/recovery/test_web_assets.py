"""Studio is the only served UI; retired assets and source files are private."""
from fastapi.testclient import TestClient
from peekabot.web.app import create_app


def test_assets():
    with TestClient(create_app(run_clock=False)) as c:
        studio = c.get("/peekabot")
        assert studio.status_code == 200
        assert "<title>Peekabot</title>" in studio.text
        assert "Planning map" in studio.text
        for alias in ("/", "/active-perception"):
            redirect = c.get(alias, follow_redirects=False)
            assert redirect.status_code == 307
            assert redirect.headers["location"] == "/peekabot"
            assert c.get(alias).text == studio.text
        for name in ("main.js", "core.js", "scene.js", "studio.css", "pose.js", "session.js"):
            assert c.get("/assets/studio/" + name).status_code == 200
        for name in ("index.html", "active_perception.html", "active_perception.js",
                     "map.js", "pipeline.js", "depth.js", "spatial.js", "style.css",
                     "../app.py", "studio/../../app.py"):
            assert c.get("/assets/" + name).status_code == 404
        assert c.get("/healthz").status_code == 200
        assert c.get("/api/v1/atlas/status").status_code == 200
