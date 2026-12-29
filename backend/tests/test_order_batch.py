import uuid

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import SalesOrder
from app.seed import seed
from sqlalchemy import func, select


def _login(client, username, password):
    res = client.post("/api/auth/login", data={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_order_filters_and_batch_actions():
    try:
        seed()
    except Exception:
        pass
    client = TestClient(app)
    clerk = _login(client, "clerk", "clerk123")
    viewer = _login(client, "viewer", "viewer123")
    suffix = uuid.uuid4().hex[:8]
    created_ids = []
    try:
        for idx in range(2):
            res = client.post(
                "/api/orders",
                headers=clerk,
                json={
                    "customer_order_no": f"BAT-{suffix}-{idx}",
                    "customer_name": f"批量客户{suffix}",
                    "project_name": f"批量项目{suffix}",
                    "order_date": "2026-11-18",
                    "lines": [{
                        "material_code": "HL34073B",
                        "quantity": 1,
                        "param_raw": "长度：2",
                        "product_name": f"批量产品{suffix}",
                        "spec": "规格批",
                        "extra_fields": {"产品名称": f"批量产品{suffix}"},
                    }],
                },
            )
            assert res.status_code == 200, res.text
            created_ids.append(res.json()["id"])

        filtered = client.get(
            "/api/orders/lines",
            headers=clerk,
            params={
                "page": 1,
                "page_size": 20,
                "customer_name": f"批量客户{suffix}",
                "project_name": suffix,
                "material_code": "HL34073B",
                "status": "draft_pending",
                "line_status": "pending",
            },
        )
        assert filtered.status_code == 200, filtered.text
        assert filtered.json()["total"] == 2
        line_ids = [item["id"] for item in filtered.json()["items"]]

        denied = client.post("/api/orders/batch-confirm", headers=viewer, json={"line_ids": line_ids})
        assert denied.status_code == 403

        confirmed = client.post("/api/orders/batch-confirm", headers=clerk, json={"line_ids": [line_ids[0]]})
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["selected"] == 1
        assert confirmed.json()["confirmed"] + len(confirmed.json()["failed"]) == 1

        by_filter = client.post(
            "/api/orders/batch-confirm",
            headers=clerk,
            json={"apply_filtered": True, "filters": {"customer_order_no": f"BAT-{suffix}-1"}},
        )
        assert by_filter.status_code == 200, by_filter.text
        assert by_filter.json()["selected"] == 1

        deleted = client.post("/api/orders/batch-delete", headers=clerk, json={"line_ids": line_ids})
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted"] == 2
        created_ids = []

        empty = client.post(
            "/api/orders/batch-delete",
            headers=clerk,
            json={"apply_filtered": True, "filters": {"customer_name": f"不存在客户{suffix}"}},
        )
        assert empty.status_code == 400

        left = client.get(
            "/api/orders/lines",
            headers=clerk,
            params={"page": 1, "page_size": 20, "customer_name": f"批量客户{suffix}"},
        )
        assert left.json()["total"] == 0

        db = SessionLocal()
        try:
            imported = db.scalar(select(func.count()).select_from(SalesOrder).where(SalesOrder.source == "business_import")) or 0
            assert imported == 0
        finally:
            db.close()
    finally:
        if created_ids:
            client.post("/api/orders/batch-delete", headers=clerk, json={"ids": created_ids})
