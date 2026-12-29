import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import DbDep
from app.models import AuditLog, BomLine, OrderLineParam, ParamDef, User
from app.schemas import ParamDefIn, ParamDefOut
from app.security import ROLE_CLERK, ROLE_MASTER, ROLE_VIEWER, require_roles
from app.services.formula_engine import ALLOWED_FUNCTIONS

router = APIRouter(prefix="/params", tags=["params"])

DATA_TYPES = {"number", "text", "boolean", "enum"}
STATUSES = {"active", "inactive"}
_IDENT = re.compile(r"[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*")
_STRING = re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'')
RESERVED_NAMES = {name.casefold() for name in ALLOWED_FUNCTIONS} | {"true", "false"}


def _clean_payload(payload: ParamDefIn) -> dict:
    data = payload.model_dump()
    data["code"] = (data.get("code") or "").strip()
    data["name"] = (data.get("name") or "").strip()
    data["unit"] = (data.get("unit") or "").strip()
    data["enum_values"] = (data.get("enum_values") or "").strip()
    data["remark"] = (data.get("remark") or "").strip()
    data["data_type"] = (data.get("data_type") or "number").strip()
    data["status"] = (data.get("status") or "active").strip()
    if not data["code"]:
        raise HTTPException(400, "参数编码不能为空")
    if not data["name"]:
        raise HTTPException(400, "参数名称不能为空")
    if data["data_type"] not in DATA_TYPES:
        raise HTTPException(400, "参数类型只能是 number、text、boolean 或 enum")
    if data["status"] not in STATUSES:
        raise HTTPException(400, "参数状态只能是 active 或 inactive")
    if data["code"].casefold() in RESERVED_NAMES:
        raise HTTPException(400, "参数编码不能与公式函数或 TRUE/FALSE 相同")
    return data


def _find_code(db: Session, code: str, exclude_id: int | None = None) -> ParamDef | None:
    rows = list(db.scalars(select(ParamDef)).all())
    target = code.casefold()
    for row in rows:
        if exclude_id is not None and row.id == exclude_id:
            continue
        if row.code.casefold() == target:
            return row
    return None


def _outside_strings(formula: str) -> str:
    return _STRING.sub(lambda match: " " * len(match.group(0)), formula or "")


def formula_uses_param(formula: str, code: str) -> bool:
    target = code.casefold()
    return any(token.casefold() == target for token in _IDENT.findall(_outside_strings(formula)))


def replace_param_in_formula(formula: str, old_code: str, new_code: str) -> str:
    if not formula:
        return formula
    target = old_code.casefold()
    pieces: list[str] = []
    cursor = 0
    for match in _STRING.finditer(formula):
        pieces.append(_replace_idents(formula[cursor:match.start()], target, new_code))
        pieces.append(match.group(0))
        cursor = match.end()
    pieces.append(_replace_idents(formula[cursor:], target, new_code))
    return "".join(pieces)


def _replace_idents(text: str, old_casefold: str, new_code: str) -> str:
    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.casefold() == old_casefold and token.casefold() not in RESERVED_NAMES:
            return new_code
        return token

    return _IDENT.sub(repl, text)


def _bom_lines_using(db: Session, code: str) -> list[BomLine]:
    lines = list(db.scalars(select(BomLine)).all())
    return [
        line
        for line in lines
        if formula_uses_param(line.qty_formula, code) or formula_uses_param(line.enable_formula, code)
    ]


def _rewrite_param_references(db: Session, old_code: str, new_code: str) -> int:
    changed = 0
    for line in _bom_lines_using(db, old_code):
        next_qty = replace_param_in_formula(line.qty_formula or "", old_code, new_code)
        next_enable = replace_param_in_formula(line.enable_formula or "", old_code, new_code)
        if next_qty != (line.qty_formula or "") or next_enable != (line.enable_formula or ""):
            line.qty_formula = next_qty
            line.enable_formula = next_enable
            changed += 1
    for row in db.scalars(select(OrderLineParam)).all():
        if row.param_code.casefold() == old_code.casefold():
            row.param_code = new_code
            changed += 1
    return changed


@router.get("", response_model=list[ParamDefOut])
def list_params(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
    q: str = Query(""),
    code: str = Query(""),
    name: str = Query(""),
    data_type: str = Query(""),
    status: str = Query(""),
    required: str = Query(""),
):
    stmt = select(ParamDef)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                ParamDef.code.ilike(like),
                ParamDef.name.ilike(like),
                ParamDef.unit.ilike(like),
                ParamDef.remark.ilike(like),
                ParamDef.enum_values.ilike(like),
            )
        )
    if code.strip():
        stmt = stmt.where(ParamDef.code.ilike(f"%{code.strip()}%"))
    if name.strip():
        stmt = stmt.where(ParamDef.name.ilike(f"%{name.strip()}%"))
    if data_type.strip():
        stmt = stmt.where(ParamDef.data_type == data_type.strip())
    if status.strip():
        stmt = stmt.where(ParamDef.status == status.strip())
    if required.strip() in {"true", "false", "1", "0"}:
        stmt = stmt.where(ParamDef.required.is_(required.strip() in {"true", "1"}))
    return list(db.scalars(stmt.order_by(ParamDef.code)).all())


@router.get("/{param_id}", response_model=ParamDefOut)
def get_param(param_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    obj = db.get(ParamDef, param_id)
    if not obj:
        raise HTTPException(404, "参数不存在")
    return obj


@router.post("", response_model=ParamDefOut)
def create_param(payload: ParamDefIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    data = _clean_payload(payload)
    if _find_code(db, data["code"]):
        raise HTTPException(400, "参数编码已存在")
    obj = ParamDef(**data)
    db.add(obj)
    db.add(AuditLog(actor=user.username, action="create", entity_type="param_def", entity_id=data["code"]))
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
    data = _clean_payload(payload)
    if _find_code(db, data["code"], exclude_id=param_id):
        raise HTTPException(400, "参数编码已存在")
    old_code = obj.code
    for key, value in data.items():
        setattr(obj, key, value)
    rewritten = 0
    if old_code != data["code"]:
        rewritten = _rewrite_param_references(db, old_code, data["code"])
    db.add(
        AuditLog(
            actor=user.username,
            action="update",
            entity_type="param_def",
            entity_id=str(param_id),
            detail=f"{old_code}->{data['code']}; rewritten={rewritten}" if old_code != data["code"] else "",
        )
    )
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/{param_id}")
def delete_param(param_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    obj = db.get(ParamDef, param_id)
    if not obj:
        raise HTTPException(404, "参数不存在")
    used = _bom_lines_using(db, obj.code)
    if used:
        raise HTTPException(400, f"参数 {obj.code} 已被 {len(used)} 条 BOM 公式引用，请先修改这些公式，或将参数停用")
    db.delete(obj)
    db.add(AuditLog(actor=user.username, action="delete", entity_type="param_def", entity_id=str(param_id)))
    db.commit()
    return {"ok": True}
