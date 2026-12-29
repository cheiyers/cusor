import io
import uuid

from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.main import app
from app.seed import seed


def _login(client, username, password):
    res = client.post("/api/auth/login", data={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _xlsx(headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_order_fields_required_and_business_columns():
    try:
        seed()
    except Exception:
        pass
    client = TestClient(app)
    clerk = _login(client, "clerk", "clerk123")
    viewer = _login(client, "viewer", "viewer123")

    fields = client.get("/api/orders/fields", headers=clerk)
    assert fields.status_code == 200, fields.text
    by_key = {row["field_key"]: row for row in fields.json()}
    assert by_key["material_code"]["locked"] is True
    assert by_key["param_raw"]["locked"] is True

    denied = client.delete(f"/api/orders/fields/{by_key['material_code']['id']}", headers=clerk)
    assert denied.status_code == 400
    denied_param = client.delete(f"/api/orders/fields/{by_key['param_raw']['id']}", headers=clerk)
    assert denied_param.status_code == 400
    viewer_add = client.post("/api/orders/fields", json={"label": "不应新增"}, headers=viewer)
    assert viewer_add.status_code == 403

    label = f"临时字段{uuid.uuid4().hex[:6]}"
    created = client.post("/api/orders/fields", json={"label": label}, headers=clerk)
    assert created.status_code == 200, created.text
    field_id = created.json()["id"]
    removed = client.delete(f"/api/orders/fields/{field_id}", headers=clerk)
    assert removed.status_code == 200

    missing = client.post(
        "/api/orders",
        json={"customer_order_no": "NO-MAT", "lines": [{"material_code": "", "quantity": 1, "param_raw": "长度：1"}]},
        headers=clerk,
    )
    assert missing.status_code in {400, 422}

    suffix = uuid.uuid4().hex[:6]
    content = _xlsx(
        ["订单号", "客户名称", "HL物料号", "产品名称", "规格型号", "数量", "客户交期", "项目名称", "参数", "工地补充"],
        [[f"PO-{suffix}", "测试客户", "HL34073B", "测试产品", "规格X", 2, "2026-11-20", "测试项目", "长度：10 | 宽度：2", "工地A"]],
    )
    imported = client.post(
        "/api/orders/import",
        headers=clerk,
        files={"file": ("order.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mode": "standard"},
    )
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["customer_order_no"] == f"PO-{suffix}"
    assert body["customer_name"] == "测试客户"
    assert body["project_name"] == "测试项目"
    line = body["lines"][0]
    assert line["material_code"] == "HL34073B"
    assert line["display_fields"]["产品名称"] == "测试产品"
    assert line["display_fields"]["工地补充"] == "工地A"
    assert line["param_raw"] == "长度：10 | 宽度：2"

    listed = client.get("/api/orders/lines", params={"q": suffix, "page": 1, "page_size": 20}, headers=clerk)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    labels = [f["label"] for f in listed.json()["fields"]]
    assert "HL物料号" in labels
    assert "参数" in labels
    assert "客户名称" in labels

    no_material = _xlsx(["订单号", "数量", "参数"], [["PO-X", 1, "长度：1"]])
    rejected = client.post(
        "/api/orders/import",
        headers=clerk,
        files={"file": ("bad.xlsx", no_material, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        data={"mode": "standard"},
    )
    assert rejected.status_code == 400
    assert "料号" in rejected.text

    created_order = client.post(
        "/api/orders",
        json={
            "customer_order_no": f"MAN-{suffix}",
            "customer_name": "手工客户",
            "project_name": "手工项目",
            "header_fields": {"客户名称": "手工客户"},
            "lines": [{
                "material_code": "HL34073B",
                "quantity": 1,
                "param_raw": "长度：3",
                "extra_fields": {"产品名称": "手工产品", label: "自定义值"},
            }],
        },
        headers=clerk,
    )
    assert created_order.status_code == 200, created_order.text
    assert created_order.json()["lines"][0]["display_fields"]["产品名称"] == "手工产品"
