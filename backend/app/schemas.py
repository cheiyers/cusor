from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    display_name: str


class MaterialIn(BaseModel):
    code: str
    name: str
    spec: str = ""
    unit: str = "PCS"
    material_type: str = "raw"
    is_purchasable: bool = True
    include_in_summary: bool = False
    status: str = "active"
    remark: str = ""
    source_fields: dict[str, Any] = Field(default_factory=dict)


class MaterialBatchIn(BaseModel):
    ids: list[int] = Field(default_factory=list)
    apply_filtered: bool = False
    filters: dict[str, Any] = Field(default_factory=dict)
    status: Optional[str] = None
    material_type: Optional[str] = None
    include_in_summary: Optional[bool] = None


class BomBatchStatusIn(BaseModel):
    ids: list[int] = Field(default_factory=list)
    apply_filtered: bool = False
    filters: dict[str, Any] = Field(default_factory=dict)
    status: str


class MaterialOut(MaterialIn):
    id: int
    display_fields: dict[str, Any] = Field(default_factory=dict)

    class Config:
        from_attributes = True


class ParamDefIn(BaseModel):
    code: str
    name: str
    data_type: str = "number"
    unit: str = ""
    required: bool = False
    enum_values: str = ""
    status: str = "active"
    remark: str = ""


class ParamDefOut(ParamDefIn):
    id: int

    class Config:
        from_attributes = True


class BomLineIn(BaseModel):
    line_no: int = 10
    child_material_id: int
    qty_type: str = "fixed"
    qty_fixed: float = 1.0
    qty_formula: str = ""
    enable_formula: str = ""
    remark: str = ""


class BomLineOut(BomLineIn):
    id: int
    child_material_code: str = ""
    child_material_name: str = ""
    child_material_spec: str = ""
    display_fields: dict[str, Any] = Field(default_factory=dict)
    has_children: bool = False
    child_bom_id: int | None = None

    class Config:
        from_attributes = True


class BomHeaderIn(BaseModel):
    parent_material_id: int
    is_parametric: bool = False
    version: str = "V1"
    effective_date: Optional[date] = None
    status: str = "draft"
    is_default: bool = False
    remark: str = ""
    lines: list[BomLineIn] = Field(default_factory=list)


class BomHeaderOut(BaseModel):
    id: int
    parent_material_id: int
    parent_material_code: str = ""
    parent_material_name: str = ""
    is_parametric: bool
    version: str
    effective_date: Optional[date]
    status: str
    status_label: str = ""
    is_default: bool
    remark: str
    display_fields: dict[str, Any] = Field(default_factory=dict)
    lines: list[BomLineOut] = Field(default_factory=list)

    class Config:
        from_attributes = True


class CustomerIn(BaseModel):
    code: str
    name: str
    status: str = "active"
    default_template_id: Optional[int] = None
    remark: str = ""


class CustomerOut(CustomerIn):
    id: int

    class Config:
        from_attributes = True


class ImportFieldIn(BaseModel):
    system_field: str
    excel_header: str = ""
    excel_col_index: Optional[int] = None
    is_param_column: bool = False


class ImportTemplateIn(BaseModel):
    customer_id: Optional[int] = None
    name: str
    template_type: str = "customer_map"
    is_active: bool = True
    remark: str = ""
    fields: list[ImportFieldIn] = Field(default_factory=list)


class ImportTemplateOut(ImportTemplateIn):
    id: int

    class Config:
        from_attributes = True


class OrderLineParamOut(BaseModel):
    param_code: str
    param_value: str

    class Config:
        from_attributes = True


class OrderLineIn(BaseModel):
    line_no: int = 10
    material_code: str
    customer_material_code: str = ""
    quantity: float = 1
    delivery_date: Optional[date] = None
    param_raw: str = ""
    product_name: str = ""
    spec: str = ""
    unit: str = ""
    extra_fields: dict[str, Any] = Field(default_factory=dict)


class OrderLineOut(BaseModel):
    id: int
    line_no: int
    material_code: str
    customer_material_code: str
    quantity: float
    delivery_date: Optional[date]
    param_raw: str
    product_name: str = ""
    spec: str = ""
    unit: str = ""
    extra_fields: dict[str, Any] = Field(default_factory=dict)
    display_fields: dict[str, Any] = Field(default_factory=dict)
    status: str
    failure_code: str
    failure_reason: str
    warnings: str
    params: list[OrderLineParamOut] = Field(default_factory=list)

    class Config:
        from_attributes = True


class SalesOrderIn(BaseModel):
    customer_id: Optional[int] = None
    customer_order_no: str = ""
    customer_name: str = ""
    order_date: str = ""
    project_name: str = ""
    remark: str = ""
    header_fields: dict[str, Any] = Field(default_factory=dict)
    lines: list[OrderLineIn] = Field(default_factory=list)


class SalesOrderOut(BaseModel):
    id: int
    order_no: str
    customer_id: Optional[int]
    customer_order_no: str
    customer_name: str = ""
    order_date: str = ""
    project_name: str = ""
    source_sheet: str = ""
    header_fields: dict[str, Any] = Field(default_factory=dict)
    status: str
    source: str
    remark: str
    created_by: str
    created_at: datetime
    calculated_at: Optional[datetime]
    lines: list[OrderLineOut] = Field(default_factory=list)

    class Config:
        from_attributes = True


class OrderFieldIn(BaseModel):
    label: str
    show_in_list: bool = True
    show_in_form: bool = True


class OrderFieldUpdate(BaseModel):
    label: Optional[str] = None
    enabled: Optional[bool] = None
    show_in_list: Optional[bool] = None
    show_in_form: Optional[bool] = None


class OrderFieldOut(BaseModel):
    id: int
    field_key: str
    label: str
    locked: bool
    enabled: bool
    show_in_list: bool
    show_in_form: bool
    sort_order: int

    class Config:
        from_attributes = True


class OrderBatchIn(BaseModel):
    ids: list[int] = Field(default_factory=list)
    line_ids: list[int] = Field(default_factory=list)
    apply_filtered: bool = False
    filters: dict[str, Any] = Field(default_factory=dict)


class ExportColumnIn(BaseModel):
    source_field: str = ""
    export_header: str
    constant_value: str = ""
    enabled: bool = True
    sort_order: int = 0


class ExportColumnOut(ExportColumnIn):
    id: int

    class Config:
        from_attributes = True


class ExportTemplateIn(BaseModel):
    name: str
    dataset: str
    is_default: bool = False
    remark: str = ""
    columns: list[ExportColumnIn] = Field(default_factory=list)


class ExportTemplateOut(ExportTemplateIn):
    id: int
    created_by: str = ""
    columns: list[ExportColumnOut] = Field(default_factory=list)

    class Config:
        from_attributes = True


class ConfirmIn(BaseModel):
    line_ids: Optional[list[int]] = None


class FormulaTrialIn(BaseModel):
    formula: str
    params: dict[str, Any] = Field(default_factory=dict)


class RequirementDetailOut(BaseModel):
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

    class Config:
        from_attributes = True


class RequirementSummaryOut(BaseModel):
    material_code: str
    material_name: str
    material_type: str
    unit: str
    quantity: float
    is_semi: bool

    class Config:
        from_attributes = True
