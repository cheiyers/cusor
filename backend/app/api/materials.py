from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select

from app.api.deps import DbDep
from app.models import User, AuditLog, Material
from app.schemas import MaterialIn, MaterialOut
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


@router.get("")
def list_materials(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
    q: str | None = Query(None, description="按物料号/名称模糊搜索"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    page: int | None = Query(None, ge=1),
    page_size: int | None = Query(None, ge=1, le=200),
):
    stmt = select(Material).order_by(Material.code)
    count_stmt = select(func.count()).select_from(Material)
    if q:
        like = f"%{q.strip()}%"
        cond = or_(Material.code.like(like), Material.name.like(like))
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)
    if page is not None:
        size = page_size or 20
        total = db.scalar(count_stmt) or 0
        rows = list(db.scalars(stmt.offset((page - 1) * size).limit(size)).all())
        return {"items": [_to_out(row) for row in rows], "total": total, "page": page, "page_size": size}
    rows = list(db.scalars(stmt.offset(offset).limit(limit)).all())
    return [_to_out(row) for row in rows]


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
