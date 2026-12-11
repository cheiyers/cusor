from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import OrderFieldDef
from app.source_fields import dump_fields, parse_fields

DEFAULT_FIELDS = [
    ("customer_order_no", "订单号", False, ["订单号", "销售订单号", "采购单号", "SL order", "销售单号"]),
    ("order_date", "日期", False, ["日期", "订单日期", "订单时间"]),
    ("customer_name", "客户名称", False, ["客户名称"]),
    ("material_code", "HL物料号", True, ["HL物料号", "本公司物料号", "海联料号", "物料号", "物料代码", "本公司料号"]),
    ("customer_material_code", "客户物料号", False, ["客户物料号"]),
    ("product_name", "产品名称", False, ["产品名称", "海联名称"]),
    ("spec", "规格型号", False, ["规格型号", "海联规格型号", "巨通规格型号"]),
    ("unit", "单位", False, ["单位"]),
    ("quantity", "数量", False, ["数量"]),
    ("delivery_date", "客户交期", False, ["客户交期", "客户预交期", "到货日期"]),
    ("project_name", "项目名称", False, ["项目名称"]),
    ("param_raw", "参数", True, ["参数", "参数列", "参数内容"]),
    ("remark", "备注", False, ["备注"]),
    ("line_no", "行号", False, ["行号"]),
    ("source_sheet", "来源表", False, ["来源表"]),
]

SHEET1_LABELS = [
    "订单号", "日期", "月1", "客户名称", "HL物料号", "客户物料号", "产品名称", "规格型号", "单位", "数量",
    "单价（未税）", "单价总额", "物料属性", "客户交期", "月2", "预计发货日", "行号", "客户物料描述", "日",
    "实际发货日", "库存", "周", "月4", "延期预警", "备注", "账期", "备注1", "备注2", "备注3", "对账日",
    "开票日", "发票号", "快递单号", "应收款月份", "实际付款日", "是否关闭", "开票", "未出货", "发货年份", "项目名称", "参数",
]


def _aliases(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    return [str(x) for x in data] if isinstance(data, list) else []


def ensure_order_fields(db: Session) -> None:
    existing = {row.field_key: row for row in db.scalars(select(OrderFieldDef)).all()}
    labels = {row.label for row in existing.values()}
    order = 10
    for key, label, locked, aliases in DEFAULT_FIELDS:
        if key not in existing and label not in labels:
            db.add(
                OrderFieldDef(
                    field_key=key,
                    label=label,
                    aliases=json.dumps(aliases, ensure_ascii=False),
                    locked=locked,
                    enabled=True,
                    show_in_list=True,
                    show_in_form=True,
                    sort_order=order,
                )
            )
            labels.add(label)
        order += 10
    for label in SHEET1_LABELS:
        if label in labels:
            continue
        key = f"col_{abs(hash(label)) % 10_000_000}_{len(labels)}"
        db.add(
            OrderFieldDef(
                field_key=key,
                label=label,
                aliases=json.dumps([label], ensure_ascii=False),
                locked=False,
                enabled=True,
                show_in_list=True,
                show_in_form=True,
                sort_order=order,
            )
        )
        labels.add(label)
        order += 10
    db.flush()
    # Locked fields must stay available even if a previous version disabled them.
    for row in db.scalars(select(OrderFieldDef).where(OrderFieldDef.locked.is_(True))).all():
        row.enabled = True
        row.show_in_form = True
        row.show_in_list = True
    db.flush()


def list_fields(db: Session, *, enabled_only: bool = False) -> list[OrderFieldDef]:
    ensure_order_fields(db)
    stmt = select(OrderFieldDef).order_by(OrderFieldDef.sort_order, OrderFieldDef.id)
    if enabled_only:
        stmt = stmt.where(OrderFieldDef.enabled.is_(True))
    return list(db.scalars(stmt).all())


def alias_index(db: Session) -> dict[str, OrderFieldDef]:
    index: dict[str, OrderFieldDef] = {}
    for field in list_fields(db):
        names = [field.label, field.field_key, *_aliases(field.aliases)]
        for name in names:
            index.setdefault(str(name).strip(), field)
    return index


def register_header(db: Session, header: str) -> OrderFieldDef | None:
    text = (header or "").strip()
    if not text:
        return None
    index = alias_index(db)
    if text in index:
        return index[text]
    base = text.split("#", 1)[0]
    if base in index and text == base:
        return index[base]
    existing_labels = {row.label for row in db.scalars(select(OrderFieldDef)).all()}
    label = text if text not in existing_labels else text
    if label in existing_labels:
        return next(row for row in db.scalars(select(OrderFieldDef)).all() if row.label == label)
    key = f"ext_{abs(hash(label)) % 10_000_000}_{len(existing_labels)}"
    while db.scalars(select(OrderFieldDef).where(OrderFieldDef.field_key == key)).first():
        key = f"{key}_x"
    row = OrderFieldDef(
        field_key=key,
        label=label,
        aliases=json.dumps([label, base], ensure_ascii=False),
        locked=False,
        enabled=True,
        show_in_list=True,
        show_in_form=True,
        sort_order=1000 + len(existing_labels),
    )
    db.add(row)
    db.flush()
    return row


def line_display(line, order=None) -> dict[str, Any]:
    extra = parse_fields(getattr(line, "extra_fields", "") or "")
    values = dict(extra)
    values.setdefault("HL物料号", line.material_code)
    values.setdefault("本公司物料号", line.material_code)
    values.setdefault("客户物料号", line.customer_material_code or "")
    values.setdefault("数量", line.quantity)
    values.setdefault("客户交期", line.delivery_date.isoformat() if line.delivery_date else "")
    values.setdefault("参数", line.param_raw or "")
    values.setdefault("产品名称", line.product_name or values.get("产品名称", ""))
    values.setdefault("规格型号", line.spec or values.get("规格型号", ""))
    values.setdefault("单位", line.unit or values.get("单位", ""))
    values.setdefault("行号", line.line_no)
    if order is not None:
        header = parse_fields(getattr(order, "header_fields", "") or "")
        for key, value in header.items():
            values.setdefault(key, value)
        values.setdefault("订单号", order.customer_order_no or "")
        values.setdefault("客户名称", order.customer_name or "")
        values.setdefault("日期", order.order_date or "")
        values.setdefault("项目名称", order.project_name or "")
        values.setdefault("来源表", order.source_sheet or "")
    return values


def store_extra(data: dict[str, Any] | None) -> str:
    clean = {str(k): "" if v is None else v for k, v in (data or {}).items()}
    return dump_fields(clean)
