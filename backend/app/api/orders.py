from __future__ import annotations

import io
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DbDep
from app.models import (
    User,
    AuditLog,
    OrderLine,
    OrderLineParam,
    RequirementDetail,
    RequirementSnapshot,
    RequirementSummaryLine,
    SalesOrder,
)
from app.schemas import (
    ConfirmIn,
    OrderLineIn,
    RequirementDetailOut,
    RequirementSummaryOut,
    SalesOrderIn,
    SalesOrderOut,
)
from app.security import ROLE_CLERK, ROLE_MASTER, ROLE_VIEWER, require_roles
from app.services.import_orders import import_excel
from app.services.order_calc import clear_line_snapshot, confirm_and_calculate, mark_line_stale_on_edit
from app.services.param_parser import parse_param_column

router = APIRouter(prefix="/orders", tags=["orders"])


def _load_order(db: DbDep, order_id: int) -> SalesOrder:
    order = db.scalars(
        select(SalesOrder)
        .where(SalesOrder.id == order_id)
        .options(
            selectinload(SalesOrder.lines).selectinload(OrderLine.params),
            selectinload(SalesOrder.lines).selectinload(OrderLine.snapshot),
        )
    ).first()
    if not order:
        raise HTTPException(404, "订单不存在")
    return order


@router.get("", response_model=list[SalesOrderOut])
def list_orders(db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    rows = db.scalars(
        select(SalesOrder)
        .options(selectinload(SalesOrder.lines).selectinload(OrderLine.params))
        .order_by(SalesOrder.id.desc())
    ).all()
    return rows


@router.get("/summary/aggregate", response_model=list[RequirementSummaryOut])
def aggregate_summary(
    db: DbDep,
    include_semi: bool = Query(False),
    customer_id: int | None = Query(None),
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
):
    q = select(SalesOrder).options(
        selectinload(SalesOrder.lines).selectinload(OrderLine.snapshot).selectinload(RequirementSnapshot.summary_lines)
    )
    if customer_id:
        q = q.where(SalesOrder.customer_id == customer_id)
    orders = db.scalars(q).all()
    agg: dict[str, RequirementSummaryOut] = {}
    for order in orders:
        for line in order.lines:
            if line.status != "success" or not line.snapshot:
                continue
            for s in line.snapshot.summary_lines:
                if s.is_semi and not include_semi:
                    continue
                if s.material_code not in agg:
                    agg[s.material_code] = RequirementSummaryOut(
                        material_code=s.material_code,
                        material_name=s.material_name,
                        material_type=s.material_type,
                        unit=s.unit,
                        quantity=0.0,
                        is_semi=s.is_semi,
                    )
                agg[s.material_code].quantity += s.quantity
    return list(agg.values())


@router.get("/{order_id}", response_model=SalesOrderOut)
def get_order(order_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    return _load_order(db, order_id)


@router.post("", response_model=SalesOrderOut)
def create_order(payload: SalesOrderIn, db: DbDep, user: User = Depends(require_roles(ROLE_CLERK, ROLE_MASTER))):
    order = SalesOrder(
        order_no=f"SO{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}",
        customer_id=payload.customer_id,
        customer_order_no=payload.customer_order_no,
        remark=payload.remark,
        source="manual",
        status="draft_pending",
        created_by=user.username,
    )
    db.add(order)
    db.flush()
    for line_in in payload.lines:
        _add_line(db, order.id, line_in)
    db.add(AuditLog(actor=user.username, action="create", entity_type="sales_order", entity_id=str(order.id)))
    db.commit()
    return _load_order(db, order.id)


def _add_line(db: DbDep, order_id: int, line_in: OrderLineIn) -> OrderLine:
    parsed = parse_param_column(line_in.param_raw)
    line = OrderLine(
        order_id=order_id,
        line_no=line_in.line_no,
        material_code=line_in.material_code,
        customer_material_code=line_in.customer_material_code,
        quantity=line_in.quantity,
        delivery_date=line_in.delivery_date,
        param_raw=line_in.param_raw,
        status="pending",
    )
    if parsed.error_code:
        line.status = "invalid"
        line.failure_code = parsed.error_code
        line.failure_reason = parsed.error_message or ""
    if line_in.quantity <= 0:
        line.status = "invalid"
        line.failure_code = "ROW_INVALID"
        line.failure_reason = "数量必须大于 0"
    line.warnings = " | ".join(parsed.warnings)
    db.add(line)
    db.flush()
    if not parsed.error_code:
        for k, v in parsed.params.items():
            db.add(OrderLineParam(order_line_id=line.id, param_code=k, param_value=v))
    return line


@router.put("/{order_id}/lines/{line_id}", response_model=SalesOrderOut)
def update_line(
    order_id: int,
    line_id: int,
    payload: OrderLineIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_CLERK, ROLE_MASTER)),
):
    order = _load_order(db, order_id)
    line = next((l for l in order.lines if l.id == line_id), None)
    if not line:
        raise HTTPException(404, "订单行不存在")
    line.line_no = payload.line_no
    line.material_code = payload.material_code
    line.customer_material_code = payload.customer_material_code
    line.quantity = payload.quantity
    line.delivery_date = payload.delivery_date
    line.param_raw = payload.param_raw
    prev_status = line.status
    line.params.clear()
    parsed = parse_param_column(payload.param_raw)
    if payload.quantity <= 0:
        clear_line_snapshot(db, line)
        line.status = "invalid"
        line.failure_code = "ROW_INVALID"
        line.failure_reason = "数量必须大于 0"
        line.quantity = payload.quantity
    elif parsed.error_code:
        clear_line_snapshot(db, line)
        line.status = "invalid"
        line.failure_code = parsed.error_code
        line.failure_reason = parsed.error_message or ""
    else:
        for k, v in parsed.params.items():
            db.add(OrderLineParam(order_line_id=line.id, param_code=k, param_value=v))
        if prev_status in {"success", "failed", "stale"}:
            mark_line_stale_on_edit(db, line)
        elif prev_status == "invalid":
            clear_line_snapshot(db, line)
            line.status = "pending"
            line.failure_code = ""
            line.failure_reason = ""
        else:
            line.status = "pending"
            line.failure_code = ""
            line.failure_reason = ""
    line.warnings = " | ".join(parsed.warnings)
    if order.status.startswith("calc_") or order.status == "pending_recalc":
        order.status = "pending_recalc"
    db.commit()
    return _load_order(db, order_id)


@router.post("/import", response_model=SalesOrderOut)
async def import_order(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_CLERK, ROLE_MASTER)),
    file: UploadFile = File(...),
    mode: str = Form("standard"),
    template_id: int | None = Form(None),
):
    content = await file.read()
    try:
        source = "mapped_import" if mode == "mapped" else "standard_import"
        order = import_excel(db, content, source=source, template_id=template_id, actor=user.username)
        db.add(AuditLog(actor=user.username, action="import", entity_type="sales_order", entity_id=str(order.id)))
        db.commit()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _load_order(db, order.id)


@router.post("/{order_id}/confirm", response_model=SalesOrderOut)
def confirm_order(
    order_id: int,
    payload: ConfirmIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_CLERK, ROLE_MASTER)),
):
    order = _load_order(db, order_id)
    try:
        confirm_and_calculate(db, order, actor=user.username, line_ids=payload.line_ids)
        db.commit()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _load_order(db, order_id)


@router.get("/{order_id}/details", response_model=list[RequirementDetailOut])
def order_details(
    order_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))
):
    order = _load_order(db, order_id)
    details: list[RequirementDetail] = []
    for line in order.lines:
        # only successful calculated lines expose snapshot results
        if line.status != "success" or not line.snapshot:
            continue
        snap = db.scalars(
            select(RequirementSnapshot)
            .where(RequirementSnapshot.id == line.snapshot.id)
            .options(selectinload(RequirementSnapshot.details))
        ).first()
        if snap:
            details.extend(snap.details)
    return details


@router.get("/{order_id}/summary", response_model=list[RequirementSummaryOut])
def order_summary(
    order_id: int,
    db: DbDep,
    include_semi: bool = Query(False),
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
):
    order = _load_order(db, order_id)
    agg: dict[str, RequirementSummaryOut] = {}
    for line in order.lines:
        if line.status != "success" or not line.snapshot:
            continue
        snap = db.scalars(
            select(RequirementSnapshot)
            .where(RequirementSnapshot.id == line.snapshot.id)
            .options(selectinload(RequirementSnapshot.summary_lines))
        ).first()
        if not snap:
            continue
        for s in snap.summary_lines:
            if s.is_semi and not include_semi:
                continue
            if s.material_code not in agg:
                agg[s.material_code] = RequirementSummaryOut(
                    material_code=s.material_code,
                    material_name=s.material_name,
                    material_type=s.material_type,
                    unit=s.unit,
                    quantity=0.0,
                    is_semi=s.is_semi,
                )
            agg[s.material_code].quantity += s.quantity
    return list(agg.values())


@router.get("/{order_id}/export/details")
def export_details(
    order_id: int, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))
):
    details = order_details(order_id, db, user)
    order = _load_order(db, order_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "需求明细"
    ws.append(
        [
            "系统订单号",
            "销售订单号",
            "订单行路径",
            "层级",
            "母件",
            "子件",
            "名称",
            "单位",
            "需求数量",
            "行用量",
            "用量来源",
            "用量公式",
            "启用条件",
            "跳过",
            "BOM版本",
        ]
    )
    for d in details:
        ws.append(
            [
                order.order_no,
                order.customer_order_no,
                d.path,
                d.level,
                d.parent_material_code,
                d.material_code,
                d.material_name,
                d.unit,
                d.quantity,
                d.qty_per,
                d.qty_source,
                d.qty_formula,
                d.enable_formula,
                "Y" if d.skipped else "",
                d.bom_version,
            ]
        )
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{order.order_no}-details.xlsx"'},
    )


@router.get("/{order_id}/export/summary")
def export_summary(
    order_id: int,
    db: DbDep,
    include_semi: bool = Query(False),
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
):
    rows = order_summary(order_id, db, include_semi, user)
    order = _load_order(db, order_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "需求汇总"
    ws.append(["物料号", "名称", "类型", "单位", "需求合计", "半成品"])
    for r in rows:
        ws.append([r.material_code, r.material_name, r.material_type, r.unit, r.quantity, "Y" if r.is_semi else ""])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{order.order_no}-summary.xlsx"'},
    )