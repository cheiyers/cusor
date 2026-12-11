from fastapi.testclient import TestClient

from app.main import FRONTEND_DIST, app
from app.seed import seed


def test_frontend_assets_use_browser_module_mime():
    if not FRONTEND_DIST.exists():
        return
    client = TestClient(app)
    index = client.get("/")
    assert index.status_code == 200
    assert "text/html" in index.headers["content-type"]
    assert index.headers.get("cache-control") == "no-store"

    assets = list((FRONTEND_DIST / "assets").glob("*.js"))
    assert assets
    js = client.get(f"/assets/{assets[0].name}")
    assert js.status_code == 200
    assert "javascript" in js.headers["content-type"]

    missing = client.get("/assets/does-not-exist.js")
    assert missing.status_code == 404
    assert "text/html" not in missing.headers.get("content-type", "")


def test_login_still_works():
    client = TestClient(app)
    try:
        seed()
    except Exception:
        pass
    client = TestClient(app)
    res = client.post("/api/auth/login", data={"username": "admin", "password": "admin123"})
    assert res.status_code == 200, res.text
    assert res.json()["access_token"]
