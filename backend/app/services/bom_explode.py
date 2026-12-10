from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import (
    BomHeader,
    BomLine,
    Material,
    OrderLine,
    OrderLineParam,
    RequirementDetail,
    RequirementSnapshot,
    RequirementSummaryLine,
)
from app.services.errors import ExplosionError, FormulaError
from app.services.formula_engine import evaluate_enable_condition, evaluate_qty_formula, validate_formula_whitelist
@dataclass
class DetailNode:
    level: int
    parent_material_code: str
    material_code: str
    material_name: str
    unit: str
    quantity: float
    qty_per: float
    qty_source: str
    qty_formula: str
    enable_formula: str
    skipped: bool
    bom_version: str
    path: str
    material_type: str
    include_in_summary: bool


@dataclass
class ExplosionResult:
    success: bool
    failure_code: str = ""
    failure_reason: str = ""
    bom_header_id: Optional[int] = None
    bom_version: str = ""
    details: list[DetailNode] = field(default_factory=list)
    params: dict[str, str] = field(default_factory=dict)


def get_default_active_bom(db: Session, material_id: int) -> BomHeader | None:
    stmt = (
        select(BomHeader)
        .where(
            BomHeader.parent_material_id == material_id,
            BomHeader.status == "active",
            BomHeader.is_default.is_(True),
        )
        .options(selectinload(BomHeader.lines).selectinload(BomLine.child_material))
    )
    return db.scalars(stmt).first()


def explode_material(
    db: Session,
    material: Material,
    quantity: float,
    params: dict[str, str],
    *,
    level: int = 0,
    parent_code: str = "",
    path: str = "",
    stack: list[int] | None = None,
) -> ExplosionResult:
    stack = list(stack or [])
    path = path or material.code
    details: list[DetailNode] = []

    # Root detail for top-level finished good
    if level == 0:
        details.append(
            DetailNode(
                level=0,
                parent_material_code="",
                material_code=material.code,
                material_name=material.name,
                unit=material.unit,
                quantity=quantity,
                qty_per=1.0,
                qty_source="fixed",
                qty_formula="",
                enable_formula="",
                skipped=False,
                bom_version="",
                path=path,
                material_type=material.material_type,
                include_in_summary=_should_summary(material),
            )
        )

    if material.id in stack:
        raise ExplosionError("BOM_CYCLE", f"BOM 循环引用: {material.code}")
    if level > settings.max_bom_depth:
        raise ExplosionError("BOM_DEPTH_EXCEEDED", f"BOM 深度超过 {settings.max_bom_depth}")

    bom = get_default_active_bom(db, material.id)
    if bom is None:
        # 顶层订单行若为制成件/半成品/虚拟件则必须有 BOM；
        # 下层子件无 BOM 时按叶子件停止（真实主数据中常见“自制件无下级结构”）。
        if level == 0 and material.material_type in {"finished", "semi", "phantom"}:
            raise ExplosionError("BOM_NOT_FOUND", f"物料 {material.code} 无生效默认 BOM")
        return ExplosionResult(success=True, details=details, params=params)

    # Validate line shapes vs header
    for line in bom.lines:
        if not bom.is_parametric:
            if line.qty_type == "formula" or (line.qty_formula and line.qty_formula.strip()):
                raise ExplosionError("FORMULA_INVALID", f"标准 BOM 不允许用量公式 (行 {line.line_no})")
            if line.enable_formula and line.enable_formula.strip():
                raise ExplosionError("FORMULA_INVALID", f"标准 BOM 不允许启用条件 (行 {line.line_no})")
        else:
            if line.qty_type == "formula" or (line.qty_formula and line.qty_formula.strip()):
                validate_formula_whitelist(line.qty_formula)
            if line.enable_formula and line.enable_formula.strip():
                validate_formula_whitelist(line.enable_formula)

    stack.append(material.id)
    for line in bom.lines:
        child = line.child_material
        enable_formula = line.enable_formula or ""
        try:
            enabled = evaluate_enable_condition(enable_formula or None, params)
        except FormulaError as exc:
            raise ExplosionError(exc.code, f"启用条件错误(行{line.line_no}): {exc.message}") from exc

        if not enabled:
            details.append(
                DetailNode(
                    level=level + 1,
                    parent_material_code=material.code,
                    material_code=child.code,
                    material_name=child.name,
                    unit=child.unit,
                    quantity=0.0,
                    qty_per=0.0,
                    qty_source=line.qty_type,
                    qty_formula=line.qty_formula or "",
                    enable_formula=enable_formula,
                    skipped=True,
                    bom_version=bom.version,
                    path=f"{path}/{child.code}",
                    material_type=child.material_type,
                    include_in_summary=_should_summary(child),
                )
            )
            continue

        if line.qty_type == "formula" or (bom.is_parametric and line.qty_formula.strip()):
            try:
                qty_per = evaluate_qty_formula(line.qty_formula, params)
                qty_source = "formula"
            except FormulaError as exc:
                raise ExplosionError(exc.code, f"用量公式错误(行{line.line_no}): {exc.message}") from exc
        else:
            qty_per = float(line.qty_fixed or 0)
            qty_source = "fixed"
            if qty_per < 0:
                raise ExplosionError("QTY_INVALID", f"固定用量不能为负 (行 {line.line_no})")

        child_qty = quantity * qty_per
        child_path = f"{path}/{child.code}"
        details.append(
            DetailNode(
                level=level + 1,
                parent_material_code=material.code,
                material_code=child.code,
                material_name=child.name,
                unit=child.unit,
                quantity=child_qty,
                qty_per=qty_per,
                qty_source=qty_source,
                qty_formula=line.qty_formula or "",
                enable_formula=enable_formula,
                skipped=False,
                bom_version=bom.version,
                path=child_path,
                material_type=child.material_type,
                include_in_summary=_should_summary(child),
            )
        )

        # Recurse if child has structure or is not a pure raw leaf
        # 仅当子件存在生效默认 BOM 时继续向下展开
        if get_default_active_bom(db, child.id) is not None:
            sub = explode_material(
                db,
                child,
                child_qty,
                params,
                level=level + 1,
                parent_code=material.code,
                path=child_path,
                stack=stack,
            )
            details.extend(sub.details)

    return ExplosionResult(
        success=True,
        bom_header_id=bom.id,
        bom_version=bom.version,
        details=details,
        params=params,
    )


def _should_summary(material: Material) -> bool:
    if material.material_type == "raw":
        return True
    if material.material_type == "phantom":
        return False
    if material.material_type == "semi":
        return bool(material.include_in_summary)
    # finished as component: follow flag
    return bool(material.include_in_summary)


def build_summary(details: list[DetailNode], *, include_semi: bool = False) -> dict[str, dict[str, Any]]:
    """Aggregate by material. qty==0 skipped from summary by default."""
    agg: dict[str, dict[str, Any]] = {}
    for d in details:
        if d.skipped or d.quantity == 0:
            continue
        if d.level == 0:
            # top finished usually not in purchase summary
            continue
        if d.material_type == "raw":
            pass
        elif d.material_type == "semi":
            if not include_semi or not d.include_in_summary:
                continue
        elif d.material_type == "phantom":
            continue
        else:
            if not d.include_in_summary:
                continue
        item = agg.setdefault(
            d.material_code,
            {
                "material_code": d.material_code,
                "material_name": d.material_name,
                "material_type": d.material_type,
                "unit": d.unit,
                "quantity": 0.0,
                "is_semi": d.material_type == "semi",
            },
        )
        item["quantity"] += d.quantity
    return agg


def explode_order_line(db: Session, line: OrderLine) -> ExplosionResult:
    material = db.scalars(select(Material).where(Material.code == line.material_code)).first()
    if material is None:
        return ExplosionResult(
            success=False,
            failure_code="MATERIAL_NOT_FOUND",
            failure_reason=f"本公司物料号不存在: {line.material_code}",
        )
    params = {p.param_code: p.param_value for p in line.params}
    # also accept casefold lookup inside formula engine
    try:
        result = explode_material(db, material, float(line.quantity), params)
        result.params = params
        return result
    except (ExplosionError, FormulaError) as exc:
        return ExplosionResult(success=False, failure_code=exc.code, failure_reason=exc.message)


def persist_explosion(db: Session, line: OrderLine, result: ExplosionResult, *, include_semi_default: bool = False) -> None:
    # Clear old snapshot
    if line.snapshot:
        db.delete(line.snapshot)
        db.flush()

    if not result.success:
        line.status = "failed"
        line.failure_code = result.failure_code
        line.failure_reason = result.failure_reason
        return

    snap = RequirementSnapshot(
        order_line_id=line.id,
        bom_header_id=result.bom_header_id,
        bom_version=result.bom_version,
        params_json=json.dumps(result.params, ensure_ascii=False),
        calculated_at=datetime.utcnow(),
    )
    db.add(snap)
    db.flush()

    for d in result.details:
        db.add(
            RequirementDetail(
                snapshot_id=snap.id,
                level=d.level,
                parent_material_code=d.parent_material_code,
                material_code=d.material_code,
                material_name=d.material_name,
                unit=d.unit,
                quantity=d.quantity,
                qty_per=d.qty_per,
                qty_source=d.qty_source,
                qty_formula=d.qty_formula,
                enable_formula=d.enable_formula,
                skipped=d.skipped,
                bom_version=d.bom_version,
                path=d.path,
            )
        )

    # Persist raw always; semi only when material.include_in_summary.
    # API can still hide semi via include_semi query flag.
    filtered: dict[str, dict[str, Any]] = {}
    for d in result.details:
        if d.skipped or d.quantity == 0 or d.level == 0:
            continue
        if d.material_type == "raw" or (d.material_type == "semi" and d.include_in_summary):
            slot = filtered.setdefault(
                d.material_code,
                {
                    "material_code": d.material_code,
                    "material_name": d.material_name,
                    "material_type": d.material_type,
                    "unit": d.unit,
                    "quantity": 0.0,
                    "is_semi": d.material_type == "semi",
                },
            )
            slot["quantity"] += d.quantity

    for item in filtered.values():
        db.add(
            RequirementSummaryLine(
                snapshot_id=snap.id,
                material_code=item["material_code"],
                material_name=item["material_name"],
                material_type=item["material_type"],
                unit=item["unit"],
                quantity=item["quantity"],
                is_semi=item["is_semi"],
            )
        )

    line.status = "success"
    line.failure_code = ""
    line.failure_reason = ""
    line.snapshot = snap