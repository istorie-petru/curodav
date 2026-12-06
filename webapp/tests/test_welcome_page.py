"""The first-run guide: Home sends a browser there once on an empty install, and the demo set can be loaded and removed."""

from fastapi.testclient import TestClient

from src import db
from src.deps import get_db
from src.main import app


def test_guide_page_and_demo_buttons(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        app.dependency_overrides[get_db] = lambda: c
        try:
            client = TestClient(app)
            first = client.get("/", headers={"accept": "text/html"}, follow_redirects=False)
            assert first.status_code == 303 and first.headers["location"] == "/welcome"
            assert "Start here" in client.get("/welcome").text
            assert client.get("/", headers={"accept": "text/html"}, follow_redirects=False).status_code == 200
            client.post("/welcome/demo", follow_redirects=False)
            assert "Remove the demo" in client.get("/welcome").text
            client.post("/welcome/demo/remove", follow_redirects=False)
            assert "Load the demo" in client.get("/welcome").text
        finally:
            app.dependency_overrides.clear()
