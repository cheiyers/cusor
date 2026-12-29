from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import ExportTemplate, ExportTemplateColumn, Material, SalesOrder

DETAIL_FIELDS = [
    ("order_no", "系统订单号"),
    ("customer_order_no", "销售订单号"),
    ("customer_name", "客户名称"),
    ("order_date", "日期"),
    ("project_name", "项目名称"),
    ("path", "订单行路径"),
    ("level", "层级"),
    ("parent_material_code", "母件"),
    ("material_code", "子件"),
    ("material_name", "名称"),
    ("material_spec", "规格型号"),
    ("unit", "单位"),
    ("quantity", "需求数量"),
    ("qty_per", "行用量"),
    ("qty_source", "用量来源"),
    ("qty_formula", "用量公式"),
    ("enable_formula", "启用条件"),
    ("skipped", "跳过"),
    ("bom_version", "BOM版本"),
]

SUMMARY_FIELDS = [
    ("order_no", "系统订单号"),
    ("customer_order_no", "销售订单号"),
    ("customer_name", "客户名称"),
    ("material_code", "物料号"),
    ("material_name", "名称"),
    ("material_spec", "规格型号"),
    ("material_type", "类型"),
    ("unit", "单位"),
    ("quantity", "需求合计"),
    ("is_semi", "半成品"),
]

DEFAULT_DETAIL_HEADERS = [
    "order_no",
    "customer_order_no",
    "path",
    "level",
    "parent_material_code",
    "material_code",
    "material_name",
    "unit",
    "quantity",
    "qty_per",
    "qty_source",
    "qty_formula",
    "enable_formula",
    "skipped",
    "bom_version",
]

DEFAULT_SUMMARY_HEADERS = [
    "material_code",
    "material_name",
    "material_type",
    "unit",
    "quantity",
    "is_semi",
]


def field_catalog(dataset: str) -> list[dict[str, str]]:
    rows = DETAIL_FIELDS if dataset == "details" else SUMMARY_FIELDS
    return [{"key": key, "label": label} for key, label in rows]


def default_columns(dataset: str) -> list[dict[str, Any]]:
    labels = dict(DETAIL_FIELDS if dataset == "details" else SUMMARY_FIELDS)
    keys = DEFAULT_DETAIL_HEADERS if dataset == "details" else DEFAULT_SUMMARY_HEADERS
    return [
        {
            "source_field": key,
            "export_header": labels[key],
            "constant_value": "",
            "enabled": True,
            "sort_order": index,
        }
        for index, key in enumerate(keys, start=1)
    ]


def ensure_default_export_templates(db: Session) -> None:
    existing = {(row.dataset, row.name) for row in db.scalars(select(ExportTemplate)).all()}
    defaults = [
        ("details", "系统默认明细"),
        ("summary", "系统默认汇总"),
    ]
    for dataset, name in defaults:
        if (dataset, name) in existing:
            continue
        has_default = db.scalars(
            select(ExportTemplate).where(ExportTemplate.dataset == dataset, ExportTemplate.is_default.is_(True))
        ).first()
        tmpl = ExportTemplate(
            name=name,
            dataset=dataset,
            is_default=has_default is None,
            remark="系统默认导出列，可复制后改成其他系统需要的列名",
            created_by="system",
        )
        db.add(tmpl)
        db.flush()
        for col in default_columns(dataset):
            db.add(ExportTemplateColumn(template_id=tmpl.id, **col))
    db.commit()


def _material_specs(db: Session, codes: set[str]) -> dict[str, str]:
    if not codes:
        return {}
    rows = db.scalars(select(Material).where(Material.code.in_(codes))).all()
    return {row.code: row.spec or "" for row in rows}


def detail_export_rows(db: Session, order: SalesOrder, details: list[Any]) -> list[dict[str, Any]]:
    specs = _material_specs(db, {d.material_code for d in details})
    rows = []
    for d in details:
        rows.append(
            {
                "order_no": order.order_no,
                "customer_order_no": order.customer_order_no,
                "customer_name": order.customer_name or "",
                "order_date": order.order_date or "",
                "project_name": order.project_name or "",
                "path": d.path,
                "level": d.level,
                "parent_material_code": d.parent_material_code,
                "material_code": d.material_code,
                "material_name": d.material_name,
                "material_spec": specs.get(d.material_code, ""),
                "unit": d.unit,
                "quantity": d.quantity,
                "qty_per": d.qty_per,
                "qty_source": d.qty_source,
                "qty_formula": d.qty_formula,
                "enable_formula": d.enable_formula,
                "skipped": "Y" if d.skipped else "",
                "bom_version": d.bom_version,
            }
        )
    return rows


def summary_export_rows(db: Session, order: SalesOrder, summary: list[Any]) -> list[dict[str, Any]]:
    specs = _material_specs(db, {r.material_code for r in summary})
    rows = []
    for r in summary:
        rows.append(
            {
                "order_no": order.order_no,
                "customer_order_no": order.customer_order_no,
                "customer_name": order.customer_name or "",
                "material_code": r.material_code,
                "material_name": r.material_name,
                "material_spec": specs.get(r.material_code, ""),
                "material_type": r.material_type,
                "unit": r.unit,
                "quantity": r.quantity,
                "is_semi": "Y" if r.is_semi else "",
            }
        )
    return rows


def load_template(db: Session, template_id: int | None, dataset: str) -> ExportTemplate | None:
    if not template_id:
        return None
    tmpl = db.scalars(
        select(ExportTemplate)
        .where(ExportTemplate.id == template_id)
        .options(selectinload(ExportTemplate.columns))
    ).first()
    if not tmpl:
        raise ValueError("导出模板不存在")
    if tmpl.dataset != dataset:
        raise ValueError("导出模板与当前导出类型不一致")
    return tmpl


def workbook_bytes(dataset: str, rows: list[dict[str, Any]], template: ExportTemplate | None) -> bytes:
    if template:
        columns = [col for col in template.columns if col.enabled]
        if not columns:
            raise ValueError("导出模板没有启用的列")
        headers = [col.export_header or col.source_field or "列" for col in columns]
    else:
        columns = None
        labels = dict(DETAIL_FIELDS if dataset == "details" else SUMMARY_FIELDS)
        keys = DEFAULT_DETAIL_HEADERS if dataset == "details" else DEFAULT_SUMMARY_HEADERS
        headers = [labels[key] for key in keys]

    wb = Workbook()
    ws = wb.active
    ws.title = "需求明细" if dataset == "details" else "需求汇总"
    ws.append(headers)
    for row in rows:
        if columns is None:
            keys = DEFAULT_DETAIL_HEADERS if dataset == "details" else DEFAULT_SUMMARY_HEADERS
            ws.append([row.get(key, "") for key in keys])
            continue
        values = []
        for col in columns:
            if col.source_field == "__constant__":
                values.append(col.constant_value)
            else:
                values.append(row.get(col.source_field, col.constant_value or ""))
        ws.append(values)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
