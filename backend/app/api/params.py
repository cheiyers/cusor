from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import DbDep
from app.models import User, AuditLog, ParamDef
from app.schemas import ParamDefIn, ParamDefOut
from app.security import ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER, require_roles

router = APIRouter(prefix="/params", tags=["params"])


@router.get("", response_model=list[ParamDefOut])
def list_params(db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    return list(db.scalars(select(ParamDef).order_by(ParamDef.code)).all())


@router.post("", response_model=ParamDefOut)
def create_param(payload: ParamDefIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    if db.scalars(select(ParamDef).where(ParamDef.code == payload.code)).first():
        raise HTTPException(400, "参数编码已存在")
    obj = ParamDef(**payload.model_dump())
    db.add(obj)
    db.add(AuditLog(actor=user.username, action="create", entity_type="param_def", entity_id=payload.code))
    db.commit()
    db.refresh(obj)
    return obj


@router.put("/{param_id}", response_model=ParamDefOut)
def update_param(
    param_id: int, payload: ParamDefIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))
):
    obj = db.get(ParamDef, param_id)
    if not obj:
        raise HTTPException(404, "参数不存在")
    for k, v in payload.model_dump().items():
        setattr(obj, k, v)
    db.add(AuditLog(actor=user.username, action="update", entity_type="param_def", entity_id=str(param_id)))
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/{param_id}")
def delete_param(param_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    obj = db.get(ParamDef, param_id)
    if not obj:
        raise HTTPException(404, "参数不存在")
    db.delete(obj)
    db.add(AuditLog(actor=user.username, action="delete", entity_type="param_def", entity_id=str(param_id)))
    db.commit()
    return {"ok": True}