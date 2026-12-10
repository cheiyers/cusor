from __future__ import annotations

import io
from datetime import datetime
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Customer, ImportTemplate, Material, OrderLine, OrderLineParam, ParamDef, SalesOrder
from app.services.param_parser import parse_param_column

STANDARD_HEADERS = {
    "客户名称": "customer_name",
    "客户编码": "customer_code",
    "销售订单号": "customer_order_no",
    "本公司物料号": "material_code",
    "客户物料号": "customer_material_code",
    "数量": "quantity",
    "客户交期": "delivery_date",
    "参数": "param_raw",
}


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def _parse_date(value: Any):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    text = str(value).strip().replace("/", "-")
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _resolve_customer(db: Session, code: str, name: str) -> Customer | None:
    if code:
        c = db.scalars(select(Customer).where(Customer.code == code)).first()
        if c:
            return c
    if name:
        return db.scalars(select(Customer).where(Customer.name == name)).first()
    return None


def import_excel(
    db: Session,
    content: bytes,
    *,
    source: str,
    template_id: int | None,
    actor: str,
) -> SalesOrder:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise ValueError(f"文件超过 {settings.max_upload_mb}MB")

    wb = load_workbook(filename=io.BytesIO(content), data_only=True)
    ws = wb.worksheets[0]
    if ws.merged_cells.ranges:
        raise ValueError("一期不支持合并单元格")

    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise ValueError("空表格")
    headers = [_cell_str(h) for h in rows[0]]
    if not any(headers):
        raise ValueError("缺少表头")

    field_map: dict[str, int] = {}

    if source == "mapped_import" and template_id is not None:
        tmpl = db.get(ImportTemplate, template_id)
        if tmpl is None:
            raise ValueError("导入模板不存在")
        for f in tmpl.fields:
            idx = None
            if f.excel_col_index:
                idx = f.excel_col_index - 1
            elif f.excel_header:
                try:
                    idx = headers.index(f.excel_header)
                except ValueError:
                    continue
            if idx is None:
                continue
            field_map[f.system_field] = idx
        source = "mapped_import"
    else:
        for idx, h in enumerate(headers):
            if h in STANDARD_HEADERS:
                field_map[STANDARD_HEADERS[h]] = idx
        source = "standard_import"

    if "material_code" not in field_map:
        raise ValueError("缺少本公司物料号列映射")
    if "quantity" not in field_map:
        raise ValueError("缺少数量列映射")

    order = SalesOrder(
        order_no=f"SO{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}",
        status="draft_pending",
        source=source,
        created_by=actor,
    )
    db.add(order)
    db.flush()

    line_no = 10
    first_customer: Customer | None = None
    customer_order_no = ""
    param_defs = {p.code.casefold(): p for p in db.scalars(select(ParamDef)).all()}

    for raw in rows[1:]:
        if raw is None or all(v is None or str(v).strip() == "" for v in raw):
            continue

        def col(name: str) -> str:
            idx = field_map.get(name)
            if idx is None or idx >= len(raw):
                return ""
            return _cell_str(raw[idx])

        material_code = col("material_code")
        qty_text = col("quantity")
        param_raw = col("param_raw")
        cust_code = col("customer_code")
        cust_name = col("customer_name")
        customer = _resolve_customer(db, cust_code, cust_name)
        if customer and first_customer is None:
            first_customer = customer
        if col("customer_order_no") and not customer_order_no:
            customer_order_no = col("customer_order_no")

        line = OrderLine(
            order_id=order.id,
            line_no=line_no,
            material_code=material_code,
            customer_material_code=col("customer_material_code"),
            quantity=0.0,
            delivery_date=_parse_date(col("delivery_date")),
            param_raw=param_raw,
            status="pending",
        )
        line_no += 10
        warnings: list[str] = []

        if not material_code:
            line.status = "invalid"
            line.failure_code = "ROW_INVALID"
            line.failure_reason = "缺少本公司物料号"
        else:
            mat = db.scalars(select(Material).where(Material.code == material_code)).first()
            if mat is None:
                warnings.append(f"物料号 {material_code} 当前主数据不存在（确认计算时将失败）")

        try:
            qty = float(qty_text) if qty_text != "" else 0.0
        except ValueError:
            qty = 0.0
            line.status = "invalid"
            line.failure_code = "ROW_INVALID"
            line.failure_reason = f"数量非法: {qty_text}"
        if line.status != "invalid" and qty <= 0:
            line.status = "invalid"
            line.failure_code = "ROW_INVALID"
            line.failure_reason = "数量必须大于 0"
        line.quantity = qty

        parsed = parse_param_column(param_raw)
        if parsed.error_code and line.status != "invalid":
            line.status = "invalid"
            line.failure_code = parsed.error_code
            line.failure_reason = parsed.error_message or "参数解析失败"
        else:
            warnings.extend(parsed.warnings)
            for k in parsed.params:
                if k.casefold() not in param_defs:
                    warnings.append(f"未知参数名: {k}")

        line.warnings = " | ".join(warnings)
        db.add(line)
        db.flush()
        if not parsed.error_code:
            for k, v in parsed.params.items():
                db.add(OrderLineParam(order_line_id=line.id, param_code=k, param_value=v))

    if first_customer:
        order.customer_id = first_customer.id
    order.customer_order_no = customer_order_no
    db.flush()
    return order
