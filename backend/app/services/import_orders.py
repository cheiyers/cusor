from __future__ import annotations

import io
import uuid
from datetime import date, datetime, time
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Customer, ImportTemplate, Material, OrderLine, OrderLineParam, ParamDef, SalesOrder
from app.services.order_fields import alias_index, ensure_order_fields, register_header, store_extra
from app.services.param_parser import parse_param_column
from app.source_fields import dump_fields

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

MATERIAL_HEADERS = {"本公司物料号", "HL物料号", "海联料号", "物料号", "物料代码", "本公司料号"}
PARAM_HEADERS = {"参数", "参数列", "参数内容"}
ORDER_HEADERS = {"订单号", "销售订单号", "采购单号", "SL order", "销售单号"}
QTY_HEADERS = {"数量", "电梯数量"}
DATE_HEADERS = {"客户交期", "客户预交期", "到货日期"}


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, time):
        return value.strftime("%H:%M:%S")
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _parse_date(value: Any):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip().replace("/", "-")
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    return None


def _unique_headers(headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out: list[str] = []
    for header in headers:
        name = header or ""
        if not name:
            out.append("")
            continue
        if name in seen:
            seen[name] += 1
            out.append(f"{name}#{seen[name]}")
        else:
            seen[name] = 1
            out.append(name)
    return out


def _resolve_customer(db: Session, code: str, name: str) -> Customer | None:
    if code:
        found = db.scalars(select(Customer).where(Customer.code == code)).first()
        if found:
            return found
    if name:
        found = db.scalars(select(Customer).where(Customer.name == name)).first()
        if found:
            return found
        cust_code = name[:60] or "未命名客户"
        if db.scalars(select(Customer).where(Customer.code == cust_code)).first():
            cust_code = f"{cust_code[:48]}-{len(name)}"
        created = Customer(code=cust_code, name=name, status="active")
        db.add(created)
        db.flush()
        return created
    return None


def _header_index(headers: list[str], names: set[str]) -> int | None:
    for idx, header in enumerate(headers):
        base = header.split("#", 1)[0]
        if header in names or base in names:
            return idx
    return None


def _template_map(db: Session, template_id: int, headers: list[str]) -> dict[str, int]:
    tmpl = db.get(ImportTemplate, template_id)
    if tmpl is None:
        raise ValueError("导入模板不存在")
    field_map: dict[str, int] = {}
    for field in tmpl.fields:
        idx = None
        if field.excel_col_index:
            idx = field.excel_col_index - 1
        elif field.excel_header:
            for i, header in enumerate(headers):
                if header == field.excel_header or header.split("#", 1)[0] == field.excel_header:
                    idx = i
                    break
        if idx is None:
            continue
        key = "param_raw" if field.is_param_column else field.system_field
        field_map[key] = idx
    return field_map


def _material_exists(db: Session, code: str) -> bool:
    if db.scalars(select(Material).where(Material.code == code)).first():
        return True
    stripped = code.lstrip("$")
    if stripped != code and db.scalars(select(Material).where(Material.code == stripped)).first():
        return True
    return False


def import_excel(
    db: Session,
    content: bytes,
    *,
    source: str,
    template_id: int | None,
    actor: str,
    source_name: str = "",
) -> SalesOrder:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise ValueError(f"文件超过 {settings.max_upload_mb}MB")

    wb = load_workbook(filename=io.BytesIO(content), data_only=True)
    ensure_order_fields(db)
    aliases = alias_index(db)
    param_defs = {p.code.casefold(): p for p in db.scalars(select(ParamDef)).all()}

    sheets = []
    found_material = False
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        raw_headers = [_cell_str(h) for h in rows[0]]
        if not any(raw_headers):
            continue
        headers = _unique_headers(raw_headers)
        material_idx = _header_index(headers, MATERIAL_HEADERS)
        if source == "mapped_import" and template_id is not None:
            mapped = _template_map(db, template_id, headers)
            if "material_code" in mapped:
                material_idx = mapped["material_code"]
        else:
            mapped = {}
        if material_idx is None:
            for idx, header in enumerate(headers):
                field = aliases.get(header) or aliases.get(header.split("#", 1)[0])
                if field and field.field_key == "material_code":
                    material_idx = idx
                    break
        if material_idx is None:
            continue
        found_material = True
        sheets.append((ws.title, rows, headers, material_idx, mapped))

    if not found_material:
        raise ValueError("缺少本公司料号列，请保留 HL物料号、海联料号或本公司物料号")

    first_order: SalesOrder | None = None
    created: list[SalesOrder] = []

    for sheet_name, rows, headers, material_idx, mapped in sheets:
        for header in headers:
            if header:
                register_header(db, header.split("#", 1)[0] if header.split("#", 1)[0] else header)
                if "#" in header:
                    register_header(db, header)

        param_idx = mapped.get("param_raw")
        if param_idx is None:
            param_idx = _header_index(headers, PARAM_HEADERS)
        qty_idx = mapped.get("quantity")
        if qty_idx is None:
            qty_idx = _header_index(headers, {"数量"})
        if qty_idx is None:
            qty_idx = _header_index(headers, QTY_HEADERS)
        order_idx = mapped.get("customer_order_no")
        if order_idx is None:
            order_idx = _header_index(headers, ORDER_HEADERS)
        name_idx = mapped.get("customer_name")
        if name_idx is None:
            name_idx = _header_index(headers, {"客户名称"})
        code_idx = mapped.get("customer_code")
        if code_idx is None:
            code_idx = _header_index(headers, {"客户编码"})
        cust_mat_idx = mapped.get("customer_material_code")
        if cust_mat_idx is None:
            cust_mat_idx = _header_index(headers, {"客户物料号"})
        date_idx = mapped.get("delivery_date")
        if date_idx is None:
            date_idx = _header_index(headers, DATE_HEADERS)
        order_date_idx = _header_index(headers, {"日期", "订单日期", "订单时间"})
        project_idx = _header_index(headers, {"项目名称"})
        product_idx = _header_index(headers, {"产品名称", "海联名称"})
        spec_idx = _header_index(headers, {"规格型号", "海联规格型号", "巨通规格型号"})
        unit_idx = _header_index(headers, {"单位"})
        line_idx = _header_index(headers, {"行号"})

        groups: dict[str, list[tuple]] = {}
        for raw in rows[1:]:
            if raw is None or all(v is None or str(v).strip() == "" for v in raw):
                continue
            order_no = _cell_str(raw[order_idx]) if order_idx is not None and order_idx < len(raw) else ""
            groups.setdefault(order_no or sheet_name, []).append(raw)

        for order_no, group_rows in groups.items():
            order = SalesOrder(
                order_no=f"SO{uuid.uuid4().hex[:16]}",
                status="draft_pending",
                source=source_name or ("mapped_import" if source == "mapped_import" else "standard_import"),
                created_by=actor,
                customer_order_no="" if order_no == sheet_name and order_idx is None else order_no,
                source_sheet=sheet_name,
            )
            if order_no == sheet_name and (order_idx is None or not any(
                _cell_str(r[order_idx]) if order_idx < len(r) else "" for r in group_rows
            )):
                order.customer_order_no = ""
            db.add(order)
            db.flush()
            created.append(order)
            if first_order is None:
                first_order = order

            line_no = 10
            for raw in group_rows:
                def col(idx: int | None) -> Any:
                    if idx is None or idx >= len(raw):
                        return None
                    return raw[idx]

                extra = {}
                for idx, header in enumerate(headers):
                    if not header:
                        continue
                    extra[header] = _cell_str(col(idx))
                extra["来源表"] = sheet_name

                material_code = _cell_str(col(material_idx))
                param_raw = _cell_str(col(param_idx)) if param_idx is not None else ""
                qty_text = _cell_str(col(qty_idx)) if qty_idx is not None else ""
                customer = _resolve_customer(db, _cell_str(col(code_idx)), _cell_str(col(name_idx)))
                if customer and order.customer_id is None:
                    order.customer_id = customer.id
                    order.customer_name = customer.name
                if not order.customer_name:
                    order.customer_name = _cell_str(col(name_idx))
                if not order.order_date:
                    order.order_date = _cell_str(col(order_date_idx))
                if not order.project_name:
                    order.project_name = _cell_str(col(project_idx))
                if not order.header_fields:
                    order.header_fields = dump_fields(
                        {
                            "订单号": order.customer_order_no,
                            "客户名称": order.customer_name,
                            "日期": order.order_date,
                            "项目名称": order.project_name,
                            "来源表": sheet_name,
                        }
                    )

                source_line = _cell_str(col(line_idx))
                try:
                    parsed_line_no = int(float(source_line)) if source_line else line_no
                except ValueError:
                    parsed_line_no = line_no

                line = OrderLine(
                    order_id=order.id,
                    line_no=parsed_line_no,
                    material_code=material_code,
                    customer_material_code=_cell_str(col(cust_mat_idx)),
                    quantity=0.0,
                    delivery_date=_parse_date(col(date_idx)),
                    param_raw=param_raw,
                    product_name=_cell_str(col(product_idx)),
                    spec=_cell_str(col(spec_idx)),
                    unit=_cell_str(col(unit_idx)),
                    extra_fields=store_extra(extra),
                    status="pending",
                )
                line_no += 10
                warnings: list[str] = []
                if not material_code:
                    line.status = "invalid"
                    line.failure_code = "ROW_INVALID"
                    line.failure_reason = "缺少本公司物料号"
                elif not _material_exists(db, material_code):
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
                    for key in parsed.params:
                        if key.casefold() not in param_defs:
                            warnings.append(f"未知参数名: {key}")
                line.warnings = " | ".join(warnings)
                db.add(line)
                db.flush()
                if not parsed.error_code:
                    for key, value in parsed.params.items():
                        db.add(OrderLineParam(order_line_id=line.id, param_code=key, param_value=value))

    if first_order is None:
        raise ValueError("没有可导入的订单行")
    db.flush()
    return first_order
