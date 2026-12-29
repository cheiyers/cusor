import io
import uuid

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import app
from app.seed import seed


def _login(client, username, password):
    res = client.post("/api/auth/login", data={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_export_template_mapping_and_reuse():
    try:
        seed()
    except Exception:
        pass
    client = TestClient(app)
    admin = _login(client, "admin", "admin123")
    clerk = _login(client, "clerk", "clerk123")
    viewer = _login(client, "viewer", "viewer123")
    suffix = uuid.uuid4().hex[:6]
    parent_code = f"EXP-FG-{suffix}"
    child_code = f"EXP-RAW-{suffix}"

    fields = client.get("/api/export-templates/fields", params={"dataset": "summary"}, headers=clerk)
    assert fields.status_code == 200, fields.text
    assert any(item["key"] == "material_code" for item in fields.json()["fields"])

    listed = client.get("/api/export-templates", params={"dataset": "summary"}, headers=clerk)
    assert listed.status_code == 200, listed.text
    assert any(item["name"] == "系统默认汇总" for item in listed.json())

    denied = client.post(
        "/api/export-templates",
        headers=viewer,
        json={"name": "只读不可保存", "dataset": "summary", "columns": [{"source_field": "material_code", "export_header": "料号"}]},
    )
    assert denied.status_code == 403

    parent = client.post(
        "/api/materials",
        headers=admin,
        json={"code": parent_code, "name": "导出成品", "material_type": "finished", "unit": "件"},
    )
    child = client.post(
        "/api/materials",
        headers=admin,
        json={"code": child_code, "name": "导出原料", "material_type": "raw", "unit": "件"},
    )
    assert parent.status_code == 200, parent.text
    assert child.status_code == 200, child.text
    bom = client.post(
        "/api/boms",
        headers=admin,
        json={
            "parent_material_id": parent.json()["id"],
            "is_parametric": False,
            "version": "V1",
            "status": "active",
            "is_default": True,
            "lines": [{"line_no": 10, "child_material_id": child.json()["id"], "qty_fixed": 2}],
        },
    )
    assert bom.status_code == 200, bom.text

    name = f"外部系统汇总{suffix}"
    created = client.post(
        "/api/export-templates",
        headers=clerk,
        json={
            "name": name,
            "dataset": "summary",
            "is_default": False,
            "remark": "导入其他系统",
            "columns": [
                {"source_field": "material_code", "export_header": "ItemCode", "enabled": True, "sort_order": 1},
                {"source_field": "quantity", "export_header": "Qty", "enabled": True, "sort_order": 2},
                {"source_field": "__constant__", "export_header": "Warehouse", "constant_value": "WH01", "enabled": True, "sort_order": 3},
                {"source_field": "material_name", "export_header": "ItemName", "enabled": False, "sort_order": 4},
            ],
        },
    )
    assert created.status_code == 200, created.text
    template_id = created.json()["id"]

    order = client.post(
        "/api/orders",
        headers=clerk,
        json={
            "customer_order_no": f"EXP-{suffix}",
            "lines": [{"material_code": parent_code, "quantity": 2, "param_raw": ""}],
        },
    )
    assert order.status_code == 200, order.text
    order_id = order.json()["id"]
    confirmed = client.post(f"/api/orders/{order_id}/confirm", headers=clerk, json={})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "calc_all_success", confirmed.json()["lines"]

    exported = client.get(
        f"/api/orders/{order_id}/export/summary",
        headers=clerk,
        params={"template_id": template_id},
    )
    assert exported.status_code == 200, exported.text
    wb = load_workbook(io.BytesIO(exported.content))
    ws = wb.active
    headers = [cell.value for cell in next(ws.iter_rows(min_row=1, max_row=1))]
    assert headers == ["ItemCode", "Qty", "Warehouse"]
    first = [cell.value for cell in next(ws.iter_rows(min_row=2, max_row=2))]
    assert first == [child_code, 4, "WH01"]

    reused = client.get("/api/export-templates", params={"dataset": "summary"}, headers=clerk)
    assert any(item["id"] == template_id and item["name"] == name for item in reused.json())

    plain = client.get(f"/api/orders/{order_id}/export/summary", headers=clerk)
    assert plain.status_code == 200
    plain_headers = [cell.value for cell in next(load_workbook(io.BytesIO(plain.content)).active.iter_rows(min_row=1, max_row=1))]
    assert plain_headers[:2] == ["物料号", "名称"]

    client.post("/api/orders/batch-delete", headers=clerk, json={"ids": [order_id]})
    removed = client.delete(f"/api/export-templates/{template_id}", headers=clerk)
    assert removed.status_code == 200
    client.delete(f"/api/boms/{bom.json()['id']}", headers=admin)
    client.delete(f"/api/materials/{parent.json()['id']}", headers=admin)
    client.delete(f"/api/materials/{child.json()['id']}", headers=admin)
