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
    OrderFieldDef,
    OrderLine,
    OrderLineParam,
    RequirementDetail,
    RequirementSnapshot,
    RequirementSummaryLine,
    SalesOrder,
)
from app.schemas import (
    ConfirmIn,
    OrderBatchIn,
    OrderFieldIn,
    OrderFieldOut,
    OrderFieldUpdate,
    OrderLineIn,
    RequirementDetailOut,
    RequirementSummaryOut,
    SalesOrderIn,
    SalesOrderOut,
)
from app.security import ROLE_CLERK, ROLE_MASTER, ROLE_VIEWER, require_roles
from app.services.import_orders import import_excel
from app.services.order_calc import clear_line_snapshot, confirm_and_calculate, mark_line_stale_on_edit
from app.services.order_fields import ensure_order_fields, line_display, list_fields, store_extra
from app.services.param_parser import parse_param_column
from app.source_fields import parse_fields
from sqlalchemy import func, or_

router = APIRouter(prefix="/orders", tags=["orders"])


def _order_out(order: SalesOrder) -> SalesOrderOut:
    lines = []
    for line in order.lines:
        lines.append(
            {
                "id": line.id,
                "line_no": line.line_no,
                "material_code": line.material_code,
                "customer_material_code": line.customer_material_code,
                "quantity": line.quantity,
                "delivery_date": line.delivery_date,
                "param_raw": line.param_raw,
                "product_name": line.product_name or "",
                "spec": line.spec or "",
                "unit": line.unit or "",
                "extra_fields": parse_fields(line.extra_fields),
                "display_fields": line_display(line, order),
                "status": line.status,
                "failure_code": line.failure_code,
                "failure_reason": line.failure_reason,
                "warnings": line.warnings,
                "params": line.params,
            }
        )
    return SalesOrderOut(
        id=order.id,
        order_no=order.order_no,
        customer_id=order.customer_id,
        customer_order_no=order.customer_order_no,
        customer_name=order.customer_name or "",
        order_date=order.order_date or "",
        project_name=order.project_name or "",
        source_sheet=order.source_sheet or "",
        header_fields=parse_fields(order.header_fields),
        status=order.status,
        source=order.source,
        remark=order.remark or "",
        created_by=order.created_by,
        created_at=order.created_at,
        calculated_at=order.calculated_at,
        lines=lines,
    )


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
    return [_order_out(row) for row in rows]


@router.get("/fields", response_model=list[OrderFieldOut])
def get_order_fields(db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    rows = list_fields(db)
    db.commit()
    return rows


@router.post("/fields", response_model=OrderFieldOut)
def create_order_field(
    payload: OrderFieldIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK)),
):
    ensure_order_fields(db)
    label = payload.label.strip()
    if not label:
        raise HTTPException(400, "字段名称不能为空")
    if db.scalars(select(OrderFieldDef).where(OrderFieldDef.label == label)).first():
        raise HTTPException(400, "字段名称已存在")
    row = OrderFieldDef(
        field_key=f"custom_{datetime.utcnow().strftime('%H%M%S%f')}",
        label=label,
        aliases="",
        locked=False,
        enabled=True,
        show_in_list=payload.show_in_list,
        show_in_form=payload.show_in_form,
        sort_order=2000,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.put("/fields/{field_id}", response_model=OrderFieldOut)
def update_order_field(
    field_id: int,
    payload: OrderFieldUpdate,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK)),
):
    row = db.get(OrderFieldDef, field_id)
    if not row:
        raise HTTPException(404, "字段不存在")
    if row.locked and payload.enabled is False:
        raise HTTPException(400, "参数列和本公司料号不能删除")
    if row.locked and (payload.show_in_form is False or payload.show_in_list is False):
        raise HTTPException(400, "参数列和本公司料号必须保留")
    if payload.label is not None:
        label = payload.label.strip()
        if not label:
            raise HTTPException(400, "字段名称不能为空")
        row.label = label
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.show_in_list is not None:
        row.show_in_list = payload.show_in_list
    if payload.show_in_form is not None:
        row.show_in_form = payload.show_in_form
    db.commit()
    db.refresh(row)
    return row


@router.delete("/fields/{field_id}")
def delete_order_field(
    field_id: int,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK)),
):
    row = db.get(OrderFieldDef, field_id)
    if not row:
        raise HTTPException(404, "字段不存在")
    if row.locked:
        raise HTTPException(400, "参数列和本公司料号不能删除")
    row.enabled = False
    row.show_in_list = False
    row.show_in_form = False
    db.commit()
    return {"ok": True}


def _like(value) -> str | None:
    text = str(value or "").strip()
    return f"%{text}%" if text else None


def order_line_conditions(filters: dict) -> list:
    conditions = []
    keyword = _like(filters.get("q"))
    if keyword:
        conditions.append(
            or_(
                SalesOrder.order_no.like(keyword),
                SalesOrder.customer_order_no.like(keyword),
                SalesOrder.customer_name.like(keyword),
                SalesOrder.project_name.like(keyword),
                OrderLine.material_code.like(keyword),
                OrderLine.product_name.like(keyword),
                OrderLine.spec.like(keyword),
                OrderLine.extra_fields.like(keyword),
            )
        )
    for key, column in (
        ("order_no", SalesOrder.order_no),
        ("customer_order_no", SalesOrder.customer_order_no),
        ("customer_name", SalesOrder.customer_name),
        ("project_name", SalesOrder.project_name),
        ("source_sheet", SalesOrder.source_sheet),
        ("order_date", SalesOrder.order_date),
        ("source", SalesOrder.source),
        ("material_code", OrderLine.material_code),
        ("customer_material_code", OrderLine.customer_material_code),
        ("product_name", OrderLine.product_name),
        ("spec", OrderLine.spec),
        ("unit", OrderLine.unit),
        ("param_raw", OrderLine.param_raw),
    ):
        like = _like(filters.get(key))
        if like:
            conditions.append(column.like(like))
    status = str(filters.get("status") or "").strip()
    if status:
        values = [part.strip() for part in status.split(",") if part.strip()]
        if len(values) == 1:
            conditions.append(SalesOrder.status == values[0])
        elif values:
            conditions.append(SalesOrder.status.in_(values))
    line_status = str(filters.get("line_status") or "").strip()
    if line_status:
        values = [part.strip() for part in line_status.split(",") if part.strip()]
        if len(values) == 1:
            conditions.append(OrderLine.status == values[0])
        elif values:
            conditions.append(OrderLine.status.in_(values))
    return conditions


def _filtered_order_lines(filters: dict):
    stmt = select(OrderLine, SalesOrder).join(SalesOrder, SalesOrder.id == OrderLine.order_id)
    count_stmt = select(func.count()).select_from(OrderLine).join(SalesOrder, SalesOrder.id == OrderLine.order_id)
    conditions = order_line_conditions(filters or {})
    if conditions:
        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)
    return stmt, count_stmt


def _order_ids_for_batch(db: DbDep, payload: OrderBatchIn) -> list[int]:
    if payload.apply_filtered:
        stmt, _count = _filtered_order_lines(payload.filters or {})
        matched = list(dict.fromkeys(order.id for _line, order in db.execute(stmt).all()))
        if not matched:
            raise HTTPException(400, "当前筛选没有可处理的订单")
        return matched
    ids = list(payload.ids or [])
    if payload.line_ids:
        rows = db.scalars(select(OrderLine.order_id).where(OrderLine.id.in_(payload.line_ids))).all()
        ids.extend(rows)
    unique = list(dict.fromkeys(int(i) for i in ids if i))
    if not unique:
        raise HTTPException(400, "请先勾选订单")
    return unique


@router.get("/lines")
def list_order_lines(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
    q: str | None = Query(None),
    order_no: str | None = Query(None),
    customer_order_no: str | None = Query(None),
    customer_name: str | None = Query(None),
    project_name: str | None = Query(None),
    source_sheet: str | None = Query(None),
    order_date: str | None = Query(None),
    source: str | None = Query(None),
    material_code: str | None = Query(None),
    customer_material_code: str | None = Query(None),
    product_name: str | None = Query(None),
    spec: str | None = Query(None),
    unit: str | None = Query(None),
    param_raw: str | None = Query(None),
    status: str | None = Query(None),
    line_status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
):
    filters = {
        "q": q,
        "order_no": order_no,
        "customer_order_no": customer_order_no,
        "customer_name": customer_name,
        "project_name": project_name,
        "source_sheet": source_sheet,
        "order_date": order_date,
        "source": source,
        "material_code": material_code,
        "customer_material_code": customer_material_code,
        "product_name": product_name,
        "spec": spec,
        "unit": unit,
        "param_raw": param_raw,
        "status": status,
        "line_status": line_status,
    }
    stmt, count_stmt = _filtered_order_lines(filters)
    total = db.scalar(count_stmt) or 0
    rows = db.execute(
        stmt.order_by(SalesOrder.id.desc(), OrderLine.line_no, OrderLine.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = []
    for line, order in rows:
        items.append(
            {
                "id": line.id,
                "order_id": order.id,
                "order_no": order.order_no,
                "customer_order_no": order.customer_order_no,
                "status": order.status,
                "line_status": line.status,
                "source": order.source,
                "display_fields": line_display(line, order),
            }
        )
    fields = [
        {"key": f.field_key, "label": f.label, "locked": f.locked}
        for f in list_fields(db, enabled_only=True)
        if f.show_in_list
    ]
    db.commit()
    return {"items": items, "total": total, "page": page, "page_size": page_size, "fields": fields}


@router.post("/batch-confirm")
def batch_confirm_orders(
    payload: OrderBatchIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_CLERK, ROLE_MASTER)),
):
    order_ids = _order_ids_for_batch(db, payload)
    confirmed = 0
    failed = []
    for order_id in order_ids:
        order = _load_order(db, order_id)
        try:
            confirm_and_calculate(db, order, actor=user.username, line_ids=None)
            confirmed += 1
        except ValueError as exc:
            failed.append({"id": order_id, "order_no": order.order_no, "reason": str(exc)})
    db.add(
        AuditLog(
            actor=user.username,
            action="batch_confirm",
            entity_type="sales_order",
            entity_id=str(len(order_ids)),
            detail=f"confirmed={confirmed};failed={len(failed)}",
        )
    )
    db.commit()
    return {"ok": True, "selected": len(order_ids), "confirmed": confirmed, "failed": failed}


@router.post("/batch-delete")
def batch_delete_orders(
    payload: OrderBatchIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_CLERK, ROLE_MASTER)),
):
    order_ids = _order_ids_for_batch(db, payload)
    deleted = 0
    for order_id in order_ids:
        order = db.scalars(
            select(SalesOrder)
            .where(SalesOrder.id == order_id)
            .options(
                selectinload(SalesOrder.lines).selectinload(OrderLine.params),
                selectinload(SalesOrder.lines)
                .selectinload(OrderLine.snapshot)
                .selectinload(RequirementSnapshot.details),
                selectinload(SalesOrder.lines)
                .selectinload(OrderLine.snapshot)
                .selectinload(RequirementSnapshot.summary_lines),
            )
        ).first()
        if not order:
            continue
        db.delete(order)
        deleted += 1
    db.add(
        AuditLog(
            actor=user.username,
            action="batch_delete",
            entity_type="sales_order",
            entity_id=str(deleted),
            detail=f"deleted={deleted}",
        )
    )
    db.commit()
    return {"ok": True, "deleted": deleted}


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
    return _order_out(_load_order(db, order_id))


@router.post("", response_model=SalesOrderOut)
def create_order(payload: SalesOrderIn, db: DbDep, user: User = Depends(require_roles(ROLE_CLERK, ROLE_MASTER))):
    if not payload.lines:
        raise HTTPException(400, "请至少录入一行订单")
    for line_in in payload.lines:
        if not (line_in.material_code or "").strip():
            raise HTTPException(400, "本公司料号不能缺失")
    order = SalesOrder(
        order_no=f"SO{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}",
        customer_id=payload.customer_id,
        customer_order_no=payload.customer_order_no,
        customer_name=payload.customer_name,
        order_date=payload.order_date,
        project_name=payload.project_name,
        header_fields=store_extra(payload.header_fields),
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
    return _order_out(_load_order(db, order.id))


def _add_line(db: DbDep, order_id: int, line_in: OrderLineIn) -> OrderLine:
    parsed = parse_param_column(line_in.param_raw)
    line = OrderLine(
        order_id=order_id,
        line_no=line_in.line_no,
        material_code=line_in.material_code,
        customer_material_code=line_in.customer_material_code,
        quantity=line_in.quantity,
        delivery_date=line_in.delivery_date,
        param_raw=line_in.param_raw or "",
        product_name=line_in.product_name or "",
        spec=line_in.spec or "",
        unit=line_in.unit or "",
        extra_fields=store_extra(line_in.extra_fields),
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
    line.product_name = payload.product_name or line.product_name
    line.spec = payload.spec or line.spec
    line.unit = payload.unit or line.unit
    if payload.extra_fields:
        line.extra_fields = store_extra(payload.extra_fields)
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
    return _order_out(_load_order(db, order_id))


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
        db.rollback()
        raise HTTPException(400, str(exc)) from exc
    return _order_out(_load_order(db, order.id))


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
    return _order_out(_load_order(db, order_id))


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