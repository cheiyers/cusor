from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import DbDep
from app.models import User, AuditLog, BomHeader, BomLine, Material
from app.schemas import BomHeaderIn, BomHeaderOut, BomLineOut, FormulaTrialIn
from app.security import ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER, require_roles
from app.services.errors import FormulaError
from app.services.formula_engine import evaluate_enable_condition, evaluate_formula, validate_formula_whitelist
from app.source_fields import BOM_STATUSES, bom_header_display, bom_line_display, dump_fields, parse_fields

router = APIRouter(prefix="/boms", tags=["boms"])

ALLOWED_STATUSES = set(BOM_STATUSES)


def _child_bom_lookup(db: Session, material_ids: list[int]) -> dict[int, BomHeader]:
    ids = [mid for mid in material_ids if mid]
    if not ids:
        return {}
    rows = list(
        db.scalars(
            select(BomHeader).where(BomHeader.parent_material_id.in_(ids)).order_by(BomHeader.id)
        ).all()
    )
    chosen: dict[int, BomHeader] = {}

    def rank(h: BomHeader) -> tuple:
        return (
            1 if h.status == "active" else 0,
            1 if h.is_default else 0,
            h.id,
        )

    for h in rows:
        prev = chosen.get(h.parent_material_id)
        if prev is None or rank(h) > rank(prev):
            chosen[h.parent_material_id] = h
    return chosen


def _to_out(h: BomHeader, *, with_lines: bool = True, db: Session | None = None) -> BomHeaderOut:
    lines: list[BomLineOut] = []
    if with_lines:
        child_map = _child_bom_lookup(db, [l.child_material_id for l in h.lines]) if db is not None else {}
        for l in h.lines:
            child_bom = child_map.get(l.child_material_id)
            lines.append(
                BomLineOut(
                    id=l.id,
                    line_no=l.line_no,
                    child_material_id=l.child_material_id,
                    qty_type=l.qty_type,
                    qty_fixed=l.qty_fixed,
                    qty_formula=l.qty_formula or "",
                    enable_formula=l.enable_formula or "",
                    remark=l.remark or "",
                    child_material_code=l.child_material.code if l.child_material else "",
                    child_material_name=l.child_material.name if l.child_material else "",
                    child_material_spec=(l.child_material.spec or "") if l.child_material else "",
                    display_fields=bom_line_display(l),
                    has_children=child_bom is not None,
                    child_bom_id=child_bom.id if child_bom else None,
                )
            )
    return BomHeaderOut(
        id=h.id,
        parent_material_id=h.parent_material_id,
        parent_material_code=h.parent_material.code if h.parent_material else "",
        parent_material_name=h.parent_material.name if h.parent_material else "",
        is_parametric=h.is_parametric,
        version=h.version,
        effective_date=h.effective_date,
        status=h.status,
        status_label=BOM_STATUSES.get(h.status, h.status),
        is_default=h.is_default,
        remark=h.remark or "",
        display_fields=bom_header_display(h),
        lines=lines,
    )


def _validate_header_payload(payload: BomHeaderIn) -> None:
    if payload.status not in ALLOWED_STATUSES:
        raise HTTPException(400, "BOM 状态仅支持：草稿、生效、变更、停用、作废")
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


def _line_source(line, previous: dict[tuple[int, int], str], child: Material | None) -> str:
    old = previous.get((line.line_no, line.child_material_id), "")
    fields = parse_fields(old)
    fields["顺序号"] = line.line_no
    if child:
        fields.setdefault("物料代码", child.code)
        fields.setdefault("物料名称", child.name)
        fields.setdefault("规格型号", child.spec or "")
        fields.setdefault("单位", child.unit or "")
        fields["物料代码"] = child.code
        fields["物料名称"] = child.name
        fields["规格型号"] = child.spec or ""
    fields["用量"] = line.qty_fixed
    fields["备注"] = line.remark or ""
    return dump_fields(fields)


def _header_source(existing: str, payload: BomHeaderIn, parent: Material | None) -> str:
    fields = parse_fields(existing)
    if parent:
        fields["组件父阶"] = parent.code
        fields["物料名称"] = parent.name
        fields["规格型号"] = parent.spec or ""
        fields["单位"] = parent.unit or ""
    fields["BOM单号"] = payload.version
    fields["备注"] = payload.remark or ""
    fields["使用状态"] = BOM_STATUSES.get(payload.status, payload.status)
    return dump_fields(fields)


@router.get("")
def list_boms(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
    q: str | None = Query(None, description="按母件物料号/名称/版本模糊搜索"),
    include_lines: bool = Query(False, description="是否返回BOM行，默认否以提升性能"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    page: int | None = Query(None, ge=1),
    page_size: int | None = Query(None, ge=1, le=200),
    status: str | None = Query(None),
):
    stmt = select(BomHeader).options(selectinload(BomHeader.parent_material)).order_by(BomHeader.id)
    count_stmt = select(func.count()).select_from(BomHeader)
    if include_lines:
        stmt = stmt.options(selectinload(BomHeader.lines).selectinload(BomLine.child_material))
    if q:
        like = f"%{q.strip()}%"
        cond = or_(Material.code.like(like), Material.name.like(like), BomHeader.version.like(like))
        stmt = stmt.join(Material, Material.id == BomHeader.parent_material_id).where(cond)
        count_stmt = count_stmt.join(Material, Material.id == BomHeader.parent_material_id).where(cond)
    if status:
        stmt = stmt.where(BomHeader.status == status)
        count_stmt = count_stmt.where(BomHeader.status == status)
    if page is not None:
        size = page_size or 20
        total = db.scalar(count_stmt) or 0
        rows = db.scalars(stmt.offset((page - 1) * size).limit(size)).unique().all()
        return {
            "items": [_to_out(h, with_lines=include_lines, db=db) for h in rows],
            "total": total,
            "page": page,
            "page_size": size,
        }
    rows = db.scalars(stmt.offset(offset).limit(limit)).unique().all()
    return [_to_out(h, with_lines=include_lines, db=db) for h in rows]


def _load_bom(db: Session, bom_id: int) -> BomHeader | None:
    return db.scalars(
        select(BomHeader)
        .where(BomHeader.id == bom_id)
        .options(
            selectinload(BomHeader.parent_material),
            selectinload(BomHeader.lines).selectinload(BomLine.child_material),
        )
    ).first()


@router.get("/by-material/{material_id}", response_model=BomHeaderOut)
def get_bom_by_material(
    material_id: int,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
):
    chosen = _child_bom_lookup(db, [material_id]).get(material_id)
    if not chosen:
        raise HTTPException(404, "该物料没有下级 BOM")
    h = _load_bom(db, chosen.id)
    return _to_out(h, db=db)


@router.get("/{bom_id}/tree", response_model=BomHeaderOut)
def get_bom_tree(bom_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    h = _load_bom(db, bom_id)
    if not h:
        raise HTTPException(404, "BOM 不存在")
    return _to_out(h, db=db)


@router.get("/{bom_id}", response_model=BomHeaderOut)
def get_bom(bom_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    h = _load_bom(db, bom_id)
    if not h:
        raise HTTPException(404, "BOM 不存在")
    return _to_out(h, db=db)


@router.post("", response_model=BomHeaderOut)
def create_bom(payload: BomHeaderIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    parent = db.get(Material, payload.parent_material_id)
    if not parent:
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
        source_fields=_header_source("", payload, parent),
    )
    db.add(h)
    db.flush()
    for line in payload.lines:
        child = db.get(Material, line.child_material_id)
        if not child:
            raise HTTPException(400, f"子件物料不存在: {line.child_material_id}")
        db.add(BomLine(header_id=h.id, source_fields=_line_source(line, {}, child), **line.model_dump()))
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
    parent = db.get(Material, payload.parent_material_id)
    if not parent:
        raise HTTPException(400, "母件物料不存在")
    if payload.is_default and payload.status == "active":
        _clear_default(db, payload.parent_material_id, except_id=bom_id)
    previous = {(line.line_no, line.child_material_id): line.source_fields or "" for line in h.lines}
    h.parent_material_id = payload.parent_material_id
    h.is_parametric = payload.is_parametric
    h.version = payload.version
    h.effective_date = payload.effective_date
    h.status = payload.status
    h.is_default = payload.is_default
    h.remark = payload.remark
    h.source_fields = _header_source(h.source_fields or "", payload, parent)
    h.lines.clear()
    db.flush()
    for line in payload.lines:
        child = db.get(Material, line.child_material_id)
        if not child:
            raise HTTPException(400, f"子件物料不存在: {line.child_material_id}")
        db.add(
            BomLine(
                header_id=h.id,
                source_fields=_line_source(line, previous, child),
                **line.model_dump(),
            )
        )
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
