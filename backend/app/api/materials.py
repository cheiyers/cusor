from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select

from app.api.deps import DbDep
from app.models import User, AuditLog, Material
from app.schemas import MaterialIn, MaterialOut
from app.security import ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER, require_roles

router = APIRouter(prefix="/materials", tags=["materials"])


@router.get("", response_model=list[MaterialOut])
def list_materials(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
    q: str | None = Query(None, description="按物料号/名称模糊搜索"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    stmt = select(Material).order_by(Material.code)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Material.code.like(like), Material.name.like(like)))
    stmt = stmt.offset(offset).limit(limit)
    return list(db.scalars(stmt).all())


@router.post("", response_model=MaterialOut)
def create_material(
    payload: MaterialIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER)),
):
    if db.scalars(select(Material).where(Material.code == payload.code)).first():
        raise HTTPException(400, "物料号已存在")
    # PRD default: raw always summary; phantom false; semi uses flag (default false)
    data = payload.model_dump()
    if data["material_type"] == "raw":
        data["include_in_summary"] = True
    if data["material_type"] == "phantom":
        data["include_in_summary"] = False
    obj = Material(**data)
    db.add(obj)
    db.add(AuditLog(actor=user.username, action="create", entity_type="material", entity_id=payload.code))
    db.commit()
    db.refresh(obj)
    return obj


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
    data = payload.model_dump()
    if data["material_type"] == "raw":
        data["include_in_summary"] = True
    if data["material_type"] == "phantom":
        data["include_in_summary"] = False
    for k, v in data.items():
        setattr(obj, k, v)
    db.add(AuditLog(actor=user.username, action="update", entity_type="material", entity_id=str(material_id)))
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/{material_id}")
def delete_material(material_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    obj = db.get(Material, material_id)
    if not obj:
        raise HTTPException(404, "物料不存在")
    db.delete(obj)
    db.add(AuditLog(actor=user.username, action="delete", entity_type="material", entity_id=str(material_id)))
    db.commit()
    return {"ok": True}