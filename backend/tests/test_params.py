import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.seed import seed


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", data={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_param_dictionary_query_update_and_delete():
    try:
        seed()
    except Exception:
        pass
    client = TestClient(app)
    admin = _login(client, "admin", "admin123")
    clerk = _login(client, "clerk", "clerk123")
    viewer = _login(client, "viewer", "viewer123")
    suffix = uuid.uuid4().hex[:8]
    code = f"P宽{suffix}"
    renamed = f"P厚{suffix}"

    created = client.post(
        "/api/params",
        headers=admin,
        json={
            "code": code,
            "name": f"测试宽度{suffix}",
            "data_type": "number",
            "unit": "mm",
            "required": True,
            "status": "active",
            "remark": "参数维护测试",
        },
    )
    assert created.status_code == 200, created.text
    param_id = created.json()["id"]

    queried = client.get("/api/params", params={"q": suffix, "data_type": "number", "required": "true"}, headers=viewer)
    assert queried.status_code == 200, queried.text
    assert any(item["id"] == param_id for item in queried.json())

    detail = client.get(f"/api/params/{param_id}", headers=clerk)
    assert detail.status_code == 200, detail.text
    assert detail.json()["code"] == code
    assert detail.json()["unit"] == "mm"

    denied = client.put(
        f"/api/params/{param_id}",
        headers=viewer,
        json={"code": code, "name": "只读不可改", "data_type": "number"},
    )
    assert denied.status_code == 403

    updated = client.put(
        f"/api/params/{param_id}",
        headers=admin,
        json={
            "code": code,
            "name": f"测试宽度改{suffix}",
            "data_type": "number",
            "unit": "cm",
            "required": False,
            "status": "inactive",
            "remark": "已修改",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == f"测试宽度改{suffix}"
    assert updated.json()["unit"] == "cm"
    assert updated.json()["status"] == "inactive"

    duplicate = client.post(
        "/api/params",
        headers=admin,
        json={"code": code, "name": "重复编码", "data_type": "number"},
    )
    assert duplicate.status_code == 400

    parent = client.post(
        "/api/materials",
        headers=admin,
        json={"code": f"PP-{suffix}", "name": "参数母件", "material_type": "finished", "unit": "件"},
    )
    child = client.post(
        "/api/materials",
        headers=admin,
        json={"code": f"PC-{suffix}", "name": "参数子件", "material_type": "raw", "unit": "件"},
    )
    assert parent.status_code == 200, parent.text
    assert child.status_code == 200, child.text
    bom = client.post(
        "/api/boms",
        headers=admin,
        json={
            "parent_material_id": parent.json()["id"],
            "is_parametric": True,
            "version": "V1",
            "status": "draft",
            "is_default": False,
            "lines": [
                {
                    "line_no": 10,
                    "child_material_id": child.json()["id"],
                    "qty_type": "formula",
                    "qty_formula": f"{code}*2",
                    "enable_formula": f'{code}>0',
                }
            ],
        },
    )
    assert bom.status_code == 200, bom.text
    bom_id = bom.json()["id"]

    blocked = client.delete(f"/api/params/{param_id}", headers=admin)
    assert blocked.status_code == 400
    assert "BOM" in blocked.json()["detail"]

    renamed_res = client.put(
        f"/api/params/{param_id}",
        headers=admin,
        json={
            "code": renamed,
            "name": f"测试宽度改{suffix}",
            "data_type": "number",
            "unit": "cm",
            "required": False,
            "status": "active",
            "remark": "已改编码",
        },
    )
    assert renamed_res.status_code == 200, renamed_res.text
    bom_detail = client.get(f"/api/boms/{bom_id}", headers=admin)
    assert bom_detail.status_code == 200, bom_detail.text
    line = bom_detail.json()["lines"][0]
    assert line["qty_formula"] == f"{renamed}*2"
    assert line["enable_formula"] == f"{renamed}>0"

    still_blocked = client.delete(f"/api/params/{param_id}", headers=admin)
    assert still_blocked.status_code == 400

    removed_bom = client.delete(f"/api/boms/{bom_id}", headers=admin)
    assert removed_bom.status_code == 200, removed_bom.text
    removed = client.delete(f"/api/params/{param_id}", headers=admin)
    assert removed.status_code == 200, removed.text
    missing = client.get(f"/api/params/{param_id}", headers=admin)
    assert missing.status_code == 404

    client.delete(f"/api/materials/{parent.json()['id']}", headers=admin)
    client.delete(f"/api/materials/{child.json()['id']}", headers=admin)
