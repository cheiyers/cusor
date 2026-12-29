from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from app.api.deps import DbDep
from app.models import User, AuditLog, Material
from app.schemas import MaterialBatchIn, MaterialIn, MaterialOut
from app.security import ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER, require_roles
from app.source_fields import dump_fields, material_display, parse_fields

router = APIRouter(prefix="/materials", tags=["materials"])


def _to_out(obj: Material) -> MaterialOut:
    return MaterialOut(
        id=obj.id,
        code=obj.code,
        name=obj.name,
        spec=obj.spec or "",
        unit=obj.unit or "",
        material_type=obj.material_type,
        is_purchasable=obj.is_purchasable,
        include_in_summary=obj.include_in_summary,
        status=obj.status,
        remark=obj.remark or "",
        source_fields=parse_fields(obj.source_fields),
        display_fields=material_display(obj),
    )


def _apply(obj: Material, payload: MaterialIn) -> None:
    data = payload.model_dump()
    source = data.pop("source_fields", {}) or {}
    if data["material_type"] == "raw":
        data["include_in_summary"] = True
    if data["material_type"] == "phantom":
        data["include_in_summary"] = False
    for key, value in data.items():
        setattr(obj, key, value)
    merged = parse_fields(obj.source_fields)
    merged.update({str(k): "" if v is None else str(v) for k, v in source.items()})
    merged["代码"] = obj.code
    merged["名称"] = obj.name
    merged["规格型号"] = obj.spec or ""
    merged["基本计量单位"] = obj.unit or ""
    merged["备注"] = obj.remark or ""
    obj.source_fields = dump_fields(merged)


def _like(value: str | None) -> str | None:
    text = (value or "").strip()
    return f"%{text}%" if text else None


def _json_text(key: str):
    from sqlalchemy import case

    extracted = func.json_extract(Material.source_fields, f'$."{key}"')
    return case((func.json_valid(Material.source_fields) == 1, extracted), else_=None)


def material_conditions(filters: dict) -> list:
    conditions = []
    q = _like(filters.get("q"))
    if q:
        conditions.append(or_(Material.code.like(q), Material.name.like(q), Material.spec.like(q)))
    for field, column in (
        ("code", Material.code),
        ("name", Material.name),
        ("spec", Material.spec),
        ("unit", Material.unit),
        ("remark", Material.remark),
    ):
        like = _like(filters.get(field))
        if like:
            conditions.append(column.like(like))
    if filters.get("material_type"):
        conditions.append(Material.material_type == str(filters["material_type"]))
    if filters.get("status"):
        conditions.append(Material.status == str(filters["status"]))
    summary = filters.get("include_in_summary")
    if summary in (True, False, "true", "false", "1", "0"):
        conditions.append(Material.include_in_summary.is_(summary in (True, "true", "1")))
    material_attr = str(filters.get("material_attr") or "").strip()
    if material_attr:
        conditions.append(_json_text("物料属性") == material_attr)
    for key, param in (
        ("默认仓库", "warehouse"),
        ("来源", "source"),
        ("基本计量单位", "base_unit"),
    ):
        like = _like(filters.get(param))
        if like:
            conditions.append(_json_text(key).like(like))
    return conditions


def _filtered_materials(filters: dict):
    stmt = select(Material).order_by(Material.code)
    count_stmt = select(func.count()).select_from(Material)
    conditions = material_conditions(filters)
    if conditions:
        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)
    return stmt, count_stmt


@router.get("")
def list_materials(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
    q: str | None = Query(None, description="按物料号/名称模糊搜索"),
    code: str | None = Query(None),
    name: str | None = Query(None),
    spec: str | None = Query(None),
    unit: str | None = Query(None),
    remark: str | None = Query(None),
    material_type: str | None = Query(None),
    status: str | None = Query(None),
    material_attr: str | None = Query(None),
    warehouse: str | None = Query(None),
    source: str | None = Query(None),
    base_unit: str | None = Query(None),
    include_in_summary: str | None = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    page: int | None = Query(None, ge=1),
    page_size: int | None = Query(None, ge=1, le=200),
):
    filters = {
        "q": q,
        "code": code,
        "name": name,
        "spec": spec,
        "unit": unit,
        "remark": remark,
        "material_type": material_type,
        "status": status,
        "material_attr": material_attr,
        "warehouse": warehouse,
        "source": source,
        "base_unit": base_unit,
        "include_in_summary": include_in_summary,
    }
    stmt, count_stmt = _filtered_materials(filters)
    if page is not None:
        size = page_size or 20
        total = db.scalar(count_stmt) or 0
        rows = list(db.scalars(stmt.offset((page - 1) * size).limit(size)).all())
        return {"items": [_to_out(row) for row in rows], "total": total, "page": page, "page_size": size}
    rows = list(db.scalars(stmt.offset(offset).limit(limit)).all())
    return [_to_out(row) for row in rows]


@router.post("/batch-update")
def batch_update_materials(
    payload: MaterialBatchIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER)),
):
    if payload.status and payload.status not in {"active", "inactive"}:
        raise HTTPException(400, "物料状态仅支持：启用、停用")
    if payload.material_type and payload.material_type not in {"finished", "semi", "raw", "phantom"}:
        raise HTTPException(400, "物料类型不正确")
    if payload.status is None and payload.material_type is None and payload.include_in_summary is None:
        raise HTTPException(400, "请选择要批量修改的内容")
    if payload.apply_filtered:
        stmt, _count = _filtered_materials(payload.filters or {})
        rows = list(db.scalars(stmt).all())
    else:
        if not payload.ids:
            raise HTTPException(400, "请先勾选物料")
        rows = list(db.scalars(select(Material).where(Material.id.in_(payload.ids))).all())
    for obj in rows:
        if payload.status:
            obj.status = payload.status
        if payload.material_type:
            obj.material_type = payload.material_type
            if payload.material_type == "raw":
                obj.include_in_summary = True
            if payload.material_type == "phantom":
                obj.include_in_summary = False
        if payload.include_in_summary is not None and payload.material_type != "raw":
            obj.include_in_summary = payload.include_in_summary
    db.add(
        AuditLog(
            actor=user.username,
            action="batch_update",
            entity_type="material",
            entity_id=str(len(rows)),
            detail=f"count={len(rows)}",
        )
    )
    db.commit()
    return {"ok": True, "updated": len(rows)}


@router.post("", response_model=MaterialOut)
def create_material(
    payload: MaterialIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER)),
):
    if db.scalars(select(Material).where(Material.code == payload.code)).first():
        raise HTTPException(400, "物料号已存在")
    obj = Material(code=payload.code, name=payload.name)
    _apply(obj, payload)
    db.add(obj)
    db.add(AuditLog(actor=user.username, action="create", entity_type="material", entity_id=payload.code))
    db.commit()
    db.refresh(obj)
    return _to_out(obj)


@router.put("/{material_id}", response_model=MaterialOut)
def update_material(
    material_id: int,
    payload: MaterialIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER)),
):
    obj = db.get(Material, material_id)
    if not obj:
        raise HTTPException(404, "物料不存在")
    _apply(obj, payload)
    db.add(AuditLog(actor=user.username, action="update", entity_type="material", entity_id=str(material_id)))
    db.commit()
    db.refresh(obj)
    return _to_out(obj)


@router.delete("/{material_id}")
def delete_material(material_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    obj = db.get(Material, material_id)
    if not obj:
        raise HTTPException(404, "物料不存在")
    db.delete(obj)
    db.add(AuditLog(actor=user.username, action="delete", entity_type="material", entity_id=str(material_id)))
    db.commit()
    return {"ok": True}
