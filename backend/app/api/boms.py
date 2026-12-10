from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import DbDep
from app.models import User, AuditLog, BomHeader, BomLine, Material
from app.schemas import BomHeaderIn, BomHeaderOut, BomLineOut, FormulaTrialIn
from app.security import ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER, require_roles
from app.services.errors import FormulaError
from app.services.formula_engine import evaluate_enable_condition, evaluate_formula, validate_formula_whitelist

router = APIRouter(prefix="/boms", tags=["boms"])


def _to_out(h: BomHeader, *, with_lines: bool = True) -> BomHeaderOut:
    lines: list[BomLineOut] = []
    if with_lines:
        lines = [
            BomLineOut(
                id=l.id,
                line_no=l.line_no,
                child_material_id=l.child_material_id,
                qty_type=l.qty_type,
                qty_fixed=l.qty_fixed,
                qty_formula=l.qty_formula,
                enable_formula=l.enable_formula,
                remark=l.remark,
                child_material_code=l.child_material.code if l.child_material else "",
                child_material_name=l.child_material.name if l.child_material else "",
            )
            for l in h.lines
        ]
    return BomHeaderOut(
        id=h.id,
        parent_material_id=h.parent_material_id,
        parent_material_code=h.parent_material.code if h.parent_material else "",
        is_parametric=h.is_parametric,
        version=h.version,
        effective_date=h.effective_date,
        status=h.status,
        is_default=h.is_default,
        remark=h.remark,
        lines=lines,
    )


def _validate_header_payload(payload: BomHeaderIn) -> None:
    for line in payload.lines:
        if not payload.is_parametric:
            if line.qty_type == "formula" or (line.qty_formula and line.qty_formula.strip()):
                raise HTTPException(400, f"标准 BOM 不允许用量公式 (行 {line.line_no})")
            if line.enable_formula and line.enable_formula.strip():
                raise HTTPException(400, f"标准 BOM 不允许启用条件 (行 {line.line_no})")
        else:
            try:
                if line.qty_formula.strip():
                    validate_formula_whitelist(line.qty_formula)
                if line.enable_formula.strip():
                    validate_formula_whitelist(line.enable_formula)
            except FormulaError as exc:
                raise HTTPException(400, exc.message) from exc


@router.get("", response_model=list[BomHeaderOut])
def list_boms(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
    q: str | None = Query(None, description="按母件物料号/名称/版本模糊搜索"),
    include_lines: bool = Query(False, description="是否返回BOM行，默认否以提升性能"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    stmt = select(BomHeader).options(selectinload(BomHeader.parent_material)).order_by(BomHeader.id)
    if include_lines:
        stmt = stmt.options(selectinload(BomHeader.lines).selectinload(BomLine.child_material))
    if q:
        like = f"%{q.strip()}%"
        stmt = (
            stmt.join(Material, Material.id == BomHeader.parent_material_id)
            .where(or_(Material.code.like(like), Material.name.like(like), BomHeader.version.like(like)))
        )
    rows = db.scalars(stmt.offset(offset).limit(limit)).unique().all()
    return [_to_out(h, with_lines=include_lines) for h in rows]


@router.get("/{bom_id}", response_model=BomHeaderOut)
def get_bom(bom_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    h = db.scalars(
        select(BomHeader)
        .where(BomHeader.id == bom_id)
        .options(
            selectinload(BomHeader.parent_material),
            selectinload(BomHeader.lines).selectinload(BomLine.child_material),
        )
    ).first()
    if not h:
        raise HTTPException(404, "BOM 不存在")
    return _to_out(h)


@router.post("", response_model=BomHeaderOut)
def create_bom(payload: BomHeaderIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    if not db.get(Material, payload.parent_material_id):
        raise HTTPException(400, "母件物料不存在")
    _validate_header_payload(payload)
    if payload.is_default and payload.status == "active":
        _clear_default(db, payload.parent_material_id)
    h = BomHeader(
        parent_material_id=payload.parent_material_id,
        is_parametric=payload.is_parametric,
        version=payload.version,
        effective_date=payload.effective_date,
        status=payload.status,
        is_default=payload.is_default,
        remark=payload.remark,
    )
    db.add(h)
    db.flush()
    for line in payload.lines:
        if not db.get(Material, line.child_material_id):
            raise HTTPException(400, f"子件物料不存在: {line.child_material_id}")
        db.add(BomLine(header_id=h.id, **line.model_dump()))
    db.add(AuditLog(actor=user.username, action="create", entity_type="bom", entity_id=str(h.id)))
    db.commit()
    return get_bom(h.id, db, user)


@router.put("/{bom_id}", response_model=BomHeaderOut)
def update_bom(
    bom_id: int, payload: BomHeaderIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))
):
    h = db.get(BomHeader, bom_id)
    if not h:
        raise HTTPException(404, "BOM 不存在")
    _validate_header_payload(payload)
    if payload.is_default and payload.status == "active":
        _clear_default(db, payload.parent_material_id, except_id=bom_id)
    h.parent_material_id = payload.parent_material_id
    h.is_parametric = payload.is_parametric
    h.version = payload.version
    h.effective_date = payload.effective_date
    h.status = payload.status
    h.is_default = payload.is_default
    h.remark = payload.remark
    h.lines.clear()
    db.flush()
    for line in payload.lines:
        db.add(BomLine(header_id=h.id, **line.model_dump()))
    db.add(AuditLog(actor=user.username, action="update", entity_type="bom", entity_id=str(bom_id)))
    db.commit()
    return get_bom(bom_id, db, user)


def _clear_default(db: DbDep, parent_material_id: int, except_id: int | None = None) -> None:
    rows = db.scalars(select(BomHeader).where(BomHeader.parent_material_id == parent_material_id)).all()
    for r in rows:
        if except_id and r.id == except_id:
            continue
        r.is_default = False


@router.delete("/{bom_id}")
def delete_bom(bom_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    h = db.get(BomHeader, bom_id)
    if not h:
        raise HTTPException(404, "BOM 不存在")
    db.delete(h)
    db.add(AuditLog(actor=user.username, action="delete", entity_type="bom", entity_id=str(bom_id)))
    db.commit()
    return {"ok": True}


@router.post("/trial")
def trial_formula(payload: FormulaTrialIn, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK))):
    try:
        value = evaluate_formula(payload.formula, payload.params)
        enabled = evaluate_enable_condition(payload.formula, payload.params)
        return {"value": value, "truthy_as_enable": enabled}
    except FormulaError as exc:
        raise HTTPException(400, {"code": exc.code, "message": exc.message}) from exc