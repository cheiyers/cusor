import json
import uuid

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import BomHeader, BomLine, Material
from app.seed import seed


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", data={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_material_and_bom_filters_and_batch_updates():
    try:
        seed()
    except Exception:
        pass
    client = TestClient(app)
    admin = _login(client, "admin", "admin123")
    viewer = _login(client, "viewer", "viewer123")
    suffix = uuid.uuid4().hex[:8]
    parent_code = f"TF-P-{suffix}"
    child_code = f"TF-C-{suffix}"
    other_code = f"TF-O-{suffix}"
    created_materials: list[int] = []
    created_boms: list[int] = []
    db = SessionLocal()
    try:
        parent = Material(
            code=parent_code,
            name=f"筛选母件{suffix}",
            spec="规格A",
            unit="PCS",
            material_type="finished",
            status="active",
            include_in_summary=False,
            source_fields=json.dumps({"物料属性": "自制", "默认仓库": "成品仓", "来源": "测试来源"}, ensure_ascii=False),
        )
        child = Material(
            code=child_code,
            name=f"筛选子件{suffix}",
            spec="规格B",
            unit="KG",
            material_type="raw",
            status="active",
            include_in_summary=True,
            source_fields=json.dumps({"物料属性": "外购", "默认仓库": "原料仓", "来源": "采购"}, ensure_ascii=False),
        )
        other = Material(
            code=other_code,
            name=f"筛选其他{suffix}",
            spec="规格C",
            unit="PCS",
            material_type="semi",
            status="active",
            include_in_summary=False,
            source_fields=json.dumps({"物料属性": "组装件", "默认仓库": "半成品仓"}, ensure_ascii=False),
        )
        db.add_all([parent, child, other])
        db.commit()
        db.refresh(parent)
        db.refresh(child)
        db.refresh(other)
        created_materials.extend([parent.id, child.id, other.id])

        used = BomHeader(
            parent_material_id=parent.id,
            version=f"BOM-U-{suffix}",
            status="active",
            is_default=True,
            is_parametric=False,
            source_fields=json.dumps(
                {"使用状态": "使用", "审核状态": "已审核", "组别代码": f"G-{suffix}", "物料类型": "自制", "发料仓库": "一号仓"},
                ensure_ascii=False,
            ),
        )
        unused = BomHeader(
            parent_material_id=parent.id,
            version=f"BOM-N-{suffix}",
            status="changing",
            is_default=False,
            is_parametric=False,
            source_fields=json.dumps(
                {"使用状态": "未使用", "审核状态": "未审核", "组别代码": f"G-{suffix}", "物料类型": "组装件", "发料仓库": "二号仓"},
                ensure_ascii=False,
            ),
        )
        db.add_all([used, unused])
        db.commit()
        db.refresh(used)
        db.refresh(unused)
        created_boms.extend([used.id, unused.id])
        db.add(BomLine(header_id=used.id, line_no=10, child_material_id=child.id, qty_fixed=1))
        db.add(BomLine(header_id=unused.id, line_no=10, child_material_id=child.id, qty_fixed=2))
        db.commit()

        materials = client.get(
            "/api/materials",
            params={"page": 1, "page_size": 20, "code": suffix, "material_attr": "外购", "warehouse": "原料"},
            headers=admin,
        )
        assert materials.status_code == 200, materials.text
        body = materials.json()
        assert body["total"] == 1
        assert body["items"][0]["code"] == child_code

        combined = client.get(
            "/api/materials",
            params={"page": 1, "page_size": 20, "name": suffix, "material_type": "finished", "status": "active"},
            headers=admin,
        )
        assert combined.json()["total"] == 1
        assert combined.json()["items"][0]["code"] == parent_code

        denied = client.post(
            "/api/materials/batch-update",
            json={"ids": [child.id], "status": "inactive"},
            headers=viewer,
        )
        assert denied.status_code == 403

        updated = client.post(
            "/api/materials/batch-update",
            json={"ids": [child.id, other.id], "status": "inactive", "material_type": "semi"},
            headers=admin,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["updated"] == 2

        inactive = client.get(
            "/api/materials",
            params={"page": 1, "page_size": 20, "code": suffix, "status": "inactive"},
            headers=admin,
        )
        assert inactive.json()["total"] == 2

        by_filter = client.post(
            "/api/materials/batch-update",
            json={
                "apply_filtered": True,
                "filters": {"code": suffix, "status": "inactive"},
                "status": "active",
                "include_in_summary": True,
            },
            headers=admin,
        )
        assert by_filter.status_code == 200, by_filter.text
        assert by_filter.json()["updated"] == 2

        use_rows = client.get(
            "/api/boms",
            params={"page": 1, "page_size": 20, "version": suffix, "use_status": "使用", "audit_status": "已审核"},
            headers=admin,
        )
        assert use_rows.status_code == 200, use_rows.text
        assert use_rows.json()["total"] == 1
        assert use_rows.json()["items"][0]["version"] == f"BOM-U-{suffix}"

        unused_rows = client.get(
            "/api/boms",
            params={"page": 1, "page_size": 20, "parent_code": parent_code, "use_status": "未使用"},
            headers=admin,
        )
        assert unused_rows.json()["total"] == 1
        assert unused_rows.json()["items"][0]["version"] == f"BOM-N-{suffix}"

        multi_status = client.get(
            "/api/boms",
            params={"page": 1, "page_size": 20, "parent_code": parent_code, "status": "active,changing", "is_default": "true"},
            headers=admin,
        )
        assert multi_status.json()["total"] == 1
        assert multi_status.json()["items"][0]["id"] == used.id

        batch = client.post(
            "/api/boms/batch-status",
            json={"ids": [used.id, unused.id], "status": "inactive"},
            headers=admin,
        )
        assert batch.status_code == 200, batch.text
        assert batch.json()["updated"] == 2

        inactive_boms = client.get(
            "/api/boms",
            params={"page": 1, "page_size": 20, "parent_code": parent_code, "status": "inactive"},
            headers=admin,
        )
        assert inactive_boms.json()["total"] == 2

        filtered_batch = client.post(
            "/api/boms/batch-status",
            json={
                "apply_filtered": True,
                "filters": {"parent_code": parent_code, "status": "inactive", "use_status": "未使用"},
                "status": "changing",
            },
            headers=admin,
        )
        assert filtered_batch.status_code == 200, filtered_batch.text
        assert filtered_batch.json()["updated"] == 1

        after = client.get(f"/api/boms/{unused.id}", headers=admin)
        assert after.json()["status"] == "changing"
        kept = client.get(f"/api/boms/{used.id}", headers=admin)
        assert kept.json()["status"] == "inactive"
        assert kept.json()["display_fields"].get("使用状态") == "使用"
    finally:
        db.rollback()
        for bom_id in created_boms:
            header = db.get(BomHeader, bom_id)
            if header:
                db.delete(header)
        db.commit()
        for material_id in created_materials:
            material = db.get(Material, material_id)
            if material:
                db.delete(material)
        db.commit()
        db.close()
