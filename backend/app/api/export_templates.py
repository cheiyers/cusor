from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DbDep
from app.models import AuditLog, ExportTemplate, ExportTemplateColumn, User
from app.schemas import ExportTemplateIn, ExportTemplateOut
from app.security import ROLE_CLERK, ROLE_MASTER, ROLE_VIEWER, require_roles
from app.services.export_map import default_columns, ensure_default_export_templates, field_catalog

router = APIRouter(prefix="/export-templates", tags=["export-templates"])


def _out(row: ExportTemplate) -> ExportTemplateOut:
    return ExportTemplateOut.model_validate(row)


def _validate(payload: ExportTemplateIn) -> None:
    if payload.dataset not in {"details", "summary"}:
        raise HTTPException(400, "导出类型只能是明细或汇总")
    if not payload.name.strip():
        raise HTTPException(400, "模板名称不能为空")
    enabled = [col for col in payload.columns if col.enabled]
    if not enabled:
        raise HTTPException(400, "请至少保留一列导出字段")
    allowed = {item["key"] for item in field_catalog(payload.dataset)} | {"__constant__"}
    headers = []
    for col in payload.columns:
        header = col.export_header.strip()
        if not header:
            raise HTTPException(400, "导出列名不能为空")
        if col.source_field not in allowed:
            raise HTTPException(400, f"不支持的系统字段: {col.source_field}")
        if col.enabled:
            headers.append(header)
    if len(headers) != len(set(headers)):
        raise HTTPException(400, "导出列名不能重复")


def _apply_columns(db: DbDep, template: ExportTemplate, payload: ExportTemplateIn) -> None:
    template.columns.clear()
    db.flush()
    for index, col in enumerate(payload.columns, start=1):
        db.add(
            ExportTemplateColumn(
                template_id=template.id,
                source_field=col.source_field,
                export_header=col.export_header.strip(),
                constant_value=col.constant_value or "",
                enabled=col.enabled,
                sort_order=col.sort_order or index,
            )
        )


def _clear_default(db: DbDep, dataset: str, keep_id: int | None = None) -> None:
    rows = db.scalars(select(ExportTemplate).where(ExportTemplate.dataset == dataset, ExportTemplate.is_default.is_(True))).all()
    for row in rows:
        if keep_id and row.id == keep_id:
            continue
        row.is_default = False


@router.get("/fields")
def list_export_fields(
    dataset: str = Query("details"),
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
):
    if dataset not in {"details", "summary"}:
        raise HTTPException(400, "导出类型只能是明细或汇总")
    return {
        "dataset": dataset,
        "fields": field_catalog(dataset),
        "defaults": default_columns(dataset),
    }


@router.get("", response_model=list[ExportTemplateOut])
def list_export_templates(
    db: DbDep,
    dataset: str | None = Query(None),
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER)),
):
    ensure_default_export_templates(db)
    stmt = select(ExportTemplate).options(selectinload(ExportTemplate.columns)).order_by(ExportTemplate.dataset, ExportTemplate.id)
    if dataset:
        stmt = stmt.where(ExportTemplate.dataset == dataset)
    return [_out(row) for row in db.scalars(stmt).all()]


@router.post("", response_model=ExportTemplateOut)
def create_export_template(
    payload: ExportTemplateIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK)),
):
    _validate(payload)
    name = payload.name.strip()
    if db.scalars(select(ExportTemplate).where(ExportTemplate.dataset == payload.dataset, ExportTemplate.name == name)).first():
        raise HTTPException(400, "同类型下模板名称已存在")
    if payload.is_default:
        _clear_default(db, payload.dataset)
    row = ExportTemplate(
        name=name,
        dataset=payload.dataset,
        is_default=payload.is_default,
        remark=payload.remark or "",
        created_by=user.username,
    )
    db.add(row)
    db.flush()
    _apply_columns(db, row, payload)
    db.add(AuditLog(actor=user.username, action="create", entity_type="export_template", entity_id=str(row.id), detail=name))
    db.commit()
    row = db.scalars(select(ExportTemplate).where(ExportTemplate.id == row.id).options(selectinload(ExportTemplate.columns))).first()
    return _out(row)


@router.put("/{template_id}", response_model=ExportTemplateOut)
def update_export_template(
    template_id: int,
    payload: ExportTemplateIn,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK)),
):
    _validate(payload)
    row = db.get(ExportTemplate, template_id)
    if not row:
        raise HTTPException(404, "导出模板不存在")
    name = payload.name.strip()
    clash = db.scalars(
        select(ExportTemplate).where(
            ExportTemplate.dataset == payload.dataset,
            ExportTemplate.name == name,
            ExportTemplate.id != template_id,
        )
    ).first()
    if clash:
        raise HTTPException(400, "同类型下模板名称已存在")
    if payload.is_default:
        _clear_default(db, payload.dataset, keep_id=template_id)
    row.name = name
    row.dataset = payload.dataset
    row.is_default = payload.is_default
    row.remark = payload.remark or ""
    _apply_columns(db, row, payload)
    db.add(AuditLog(actor=user.username, action="update", entity_type="export_template", entity_id=str(row.id), detail=name))
    db.commit()
    row = db.scalars(select(ExportTemplate).where(ExportTemplate.id == template_id).options(selectinload(ExportTemplate.columns))).first()
    return _out(row)


@router.delete("/{template_id}")
def delete_export_template(
    template_id: int,
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK)),
):
    row = db.get(ExportTemplate, template_id)
    if not row:
        raise HTTPException(404, "导出模板不存在")
    db.delete(row)
    db.add(AuditLog(actor=user.username, action="delete", entity_type="export_template", entity_id=str(template_id)))
    db.commit()
    return {"ok": True}
