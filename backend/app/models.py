from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.utcnow()


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(128), default="")
    role: Mapped[str] = mapped_column(String(32), default="order_clerk")  # master_data / order_clerk / viewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Material(Base):
    __tablename__ = "materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(256))
    spec: Mapped[str] = mapped_column(String(256), default="")
    unit: Mapped[str] = mapped_column(String(32), default="PCS")
    # finished / semi / raw / phantom
    material_type: Mapped[str] = mapped_column(String(32), default="raw")
    is_purchasable: Mapped[bool] = mapped_column(Boolean, default=True)
    # raw always summarized in service; semi uses this flag; phantom default false
    include_in_summary: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="active")
    remark: Mapped[str] = mapped_column(Text, default="")
    source_fields: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class ParamDef(Base):
    __tablename__ = "param_defs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    # number / text / boolean / enum
    data_type: Mapped[str] = mapped_column(String(32), default="number")
    unit: Mapped[str] = mapped_column(String(32), default="")
    required: Mapped[bool] = mapped_column(Boolean, default=False)
    enum_values: Mapped[str] = mapped_column(Text, default="")  # comma separated
    status: Mapped[str] = mapped_column(String(32), default="active")
    remark: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class BomHeader(Base):
    __tablename__ = "bom_headers"
    __table_args__ = (UniqueConstraint("parent_material_id", "version", name="uq_bom_parent_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    parent_material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    is_parametric: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[str] = mapped_column(String(32), default="V1")
    effective_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # draft / active / changing / inactive / obsolete
    status: Mapped[str] = mapped_column(String(32), default="draft")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    remark: Mapped[str] = mapped_column(Text, default="")
    source_fields: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    parent_material: Mapped[Material] = relationship("Material")
    lines: Mapped[list[BomLine]] = relationship(
        "BomLine", back_populates="header", cascade="all, delete-orphan", order_by="BomLine.line_no"
    )


class BomLine(Base):
    __tablename__ = "bom_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    header_id: Mapped[int] = mapped_column(ForeignKey("bom_headers.id"), index=True)
    line_no: Mapped[int] = mapped_column(Integer, default=10)
    child_material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    # fixed / formula
    qty_type: Mapped[str] = mapped_column(String(16), default="fixed")
    qty_fixed: Mapped[float] = mapped_column(Float, default=1.0)
    qty_formula: Mapped[str] = mapped_column(Text, default="")
    enable_formula: Mapped[str] = mapped_column(Text, default="")
    remark: Mapped[str] = mapped_column(Text, default="")
    source_fields: Mapped[str] = mapped_column(Text, default="")

    header: Mapped[BomHeader] = relationship("BomHeader", back_populates="lines")
    child_material: Mapped[Material] = relationship("Material", foreign_keys=[child_material_id])


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(256), index=True)
    status: Mapped[str] = mapped_column(String(32), default="active")
    default_template_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    remark: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    templates: Mapped[list[ImportTemplate]] = relationship(
        "ImportTemplate",
        back_populates="customer",
        foreign_keys="ImportTemplate.customer_id",
        cascade="all, delete-orphan",
    )


class ImportTemplate(Base):
    __tablename__ = "import_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    # standard / customer_map
    template_type: Mapped[str] = mapped_column(String(32), default="customer_map")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    remark: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    customer: Mapped[Optional[Customer]] = relationship(
        "Customer", back_populates="templates", foreign_keys=[customer_id]
    )
    fields: Mapped[list[ImportTemplateField]] = relationship(
        "ImportTemplateField", back_populates="template", cascade="all, delete-orphan"
    )


class ImportTemplateField(Base):
    __tablename__ = "import_template_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("import_templates.id"), index=True)
    system_field: Mapped[str] = mapped_column(String(64))
    excel_header: Mapped[str] = mapped_column(String(128), default="")
    excel_col_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 1-based optional
    is_param_column: Mapped[bool] = mapped_column(Boolean, default=False)

    template: Mapped[ImportTemplate] = relationship("ImportTemplate", back_populates="fields")


class SalesOrder(Base):
    __tablename__ = "sales_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"), nullable=True, index=True)
    customer_order_no: Mapped[str] = mapped_column(String(128), default="")
    # draft_pending / calculating / calc_all_success / calc_partial / calc_all_failed / pending_recalc
    status: Mapped[str] = mapped_column(String(32), default="draft_pending", index=True)
    # standard_import / mapped_import / manual
    source: Mapped[str] = mapped_column(String(32), default="manual")
    remark: Mapped[str] = mapped_column(Text, default="")
    customer_name: Mapped[str] = mapped_column(String(256), default="")
    order_date: Mapped[str] = mapped_column(String(32), default="")
    project_name: Mapped[str] = mapped_column(String(256), default="")
    source_sheet: Mapped[str] = mapped_column(String(128), default="")
    header_fields: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    calculated_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    customer: Mapped[Optional[Customer]] = relationship("Customer")
    lines: Mapped[list[OrderLine]] = relationship(
        "OrderLine", back_populates="order", cascade="all, delete-orphan", order_by="OrderLine.line_no"
    )


class OrderLine(Base):
    __tablename__ = "order_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    line_no: Mapped[int] = mapped_column(Integer, default=10)
    material_code: Mapped[str] = mapped_column(String(64), index=True)
    customer_material_code: Mapped[str] = mapped_column(String(64), default="")
    quantity: Mapped[float] = mapped_column(Float, default=1.0)
    delivery_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    param_raw: Mapped[str] = mapped_column(Text, default="")
    product_name: Mapped[str] = mapped_column(String(256), default="")
    spec: Mapped[str] = mapped_column(String(512), default="")
    unit: Mapped[str] = mapped_column(String(32), default="")
    extra_fields: Mapped[str] = mapped_column(Text, default="")
    # pending / invalid / success / failed / stale
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    failure_code: Mapped[str] = mapped_column(String(64), default="")
    failure_reason: Mapped[str] = mapped_column(Text, default="")
    warnings: Mapped[str] = mapped_column(Text, default="")  # JSON or joined text

    order: Mapped[SalesOrder] = relationship("SalesOrder", back_populates="lines")
    params: Mapped[list[OrderLineParam]] = relationship(
        "OrderLineParam", back_populates="order_line", cascade="all, delete-orphan"
    )
    snapshot: Mapped[Optional[RequirementSnapshot]] = relationship(
        "RequirementSnapshot", back_populates="order_line", uselist=False, cascade="all, delete-orphan"
    )


class OrderLineParam(Base):
    __tablename__ = "order_line_params"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_line_id: Mapped[int] = mapped_column(ForeignKey("order_lines.id"), index=True)
    param_code: Mapped[str] = mapped_column(String(64))
    param_value: Mapped[str] = mapped_column(String(256))

    order_line: Mapped[OrderLine] = relationship("OrderLine", back_populates="params")


class OrderFieldDef(Base):
    __tablename__ = "order_field_defs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    field_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(128), unique=True)
    aliases: Mapped[str] = mapped_column(Text, default="")
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    show_in_list: Mapped[bool] = mapped_column(Boolean, default=True)
    show_in_form: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RequirementSnapshot(Base):
    __tablename__ = "requirement_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_line_id: Mapped[int] = mapped_column(ForeignKey("order_lines.id"), unique=True)
    bom_header_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bom_version: Mapped[str] = mapped_column(String(32), default="")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    calculated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    order_line: Mapped[OrderLine] = relationship("OrderLine", back_populates="snapshot")
    details: Mapped[list[RequirementDetail]] = relationship(
        "RequirementDetail", back_populates="snapshot", cascade="all, delete-orphan"
    )
    summary_lines: Mapped[list[RequirementSummaryLine]] = relationship(
        "RequirementSummaryLine", back_populates="snapshot", cascade="all, delete-orphan"
    )


class RequirementDetail(Base):
    __tablename__ = "requirement_details"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("requirement_snapshots.id"), index=True)
    level: Mapped[int] = mapped_column(Integer, default=0)
    parent_material_code: Mapped[str] = mapped_column(String(64), default="")
    material_code: Mapped[str] = mapped_column(String(64), index=True)
    material_name: Mapped[str] = mapped_column(String(256), default="")
    unit: Mapped[str] = mapped_column(String(32), default="")
    quantity: Mapped[float] = mapped_column(Float, default=0.0)
    qty_per: Mapped[float] = mapped_column(Float, default=0.0)
    qty_source: Mapped[str] = mapped_column(String(16), default="fixed")
    qty_formula: Mapped[str] = mapped_column(Text, default="")
    enable_formula: Mapped[str] = mapped_column(Text, default="")
    skipped: Mapped[bool] = mapped_column(Boolean, default=False)
    bom_version: Mapped[str] = mapped_column(String(32), default="")
    path: Mapped[str] = mapped_column(String(512), default="")

    snapshot: Mapped[RequirementSnapshot] = relationship("RequirementSnapshot", back_populates="details")


class RequirementSummaryLine(Base):
    __tablename__ = "requirement_summary_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("requirement_snapshots.id"), index=True)
    material_code: Mapped[str] = mapped_column(String(64), index=True)
    material_name: Mapped[str] = mapped_column(String(256), default="")
    material_type: Mapped[str] = mapped_column(String(32), default="")
    unit: Mapped[str] = mapped_column(String(32), default="")
    quantity: Mapped[float] = mapped_column(Float, default=0.0)
    is_semi: Mapped[bool] = mapped_column(Boolean, default=False)

    snapshot: Mapped[RequirementSnapshot] = relationship("RequirementSnapshot", back_populates="summary_lines")


class ExportTemplate(Base):
    __tablename__ = "export_templates"
    __table_args__ = (UniqueConstraint("dataset", "name", name="uq_export_template_dataset_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    # details / summary
    dataset: Mapped[str] = mapped_column(String(32), index=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    remark: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    columns: Mapped[list[ExportTemplateColumn]] = relationship(
        "ExportTemplateColumn",
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="ExportTemplateColumn.sort_order",
    )


class ExportTemplateColumn(Base):
    __tablename__ = "export_template_columns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    template_id: Mapped[int] = mapped_column(ForeignKey("export_templates.id"), index=True)
    source_field: Mapped[str] = mapped_column(String(64), default="")
    export_header: Mapped[str] = mapped_column(String(128), default="")
    constant_value: Mapped[str] = mapped_column(String(256), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    template: Mapped[ExportTemplate] = relationship("ExportTemplate", back_populates="columns")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor: Mapped[str] = mapped_column(String(64), default="")
    action: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(64), default="")
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)