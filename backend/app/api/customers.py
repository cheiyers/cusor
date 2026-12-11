from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DbDep
from app.models import User, AuditLog, Customer, ImportTemplate, ImportTemplateField
from app.schemas import CustomerIn, CustomerOut, ImportTemplateIn, ImportTemplateOut
from app.security import ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER, require_roles

router = APIRouter(tags=["customers"])


@router.get("/customers", response_model=list[CustomerOut])
def list_customers(db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    return list(db.scalars(select(Customer).order_by(Customer.code)).all())


@router.post("/customers", response_model=CustomerOut)
def create_customer(payload: CustomerIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    if db.scalars(select(Customer).where(Customer.code == payload.code)).first():
        raise HTTPException(400, "客户编码已存在")
    obj = Customer(**payload.model_dump())
    db.add(obj)
    db.add(AuditLog(actor=user.username, action="create", entity_type="customer", entity_id=payload.code))
    db.commit()
    db.refresh(obj)
    return obj


@router.put("/customers/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int, payload: CustomerIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))
):
    obj = db.get(Customer, customer_id)
    if not obj:
        raise HTTPException(404, "客户不存在")
    for k, v in payload.model_dump().items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/import-templates", response_model=list[ImportTemplateOut])
def list_templates(db: DbDep, user: User = Depends(require_roles(ROLE_MASTER, ROLE_CLERK, ROLE_VIEWER))):
    rows = db.scalars(select(ImportTemplate).options(selectinload(ImportTemplate.fields))).all()
    return rows


@router.post("/import-templates", response_model=ImportTemplateOut)
def create_template(payload: ImportTemplateIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))):
    obj = ImportTemplate(
        customer_id=payload.customer_id,
        name=payload.name,
        template_type=payload.template_type,
        is_active=payload.is_active,
        remark=payload.remark,
    )
    db.add(obj)
    db.flush()
    for f in payload.fields:
        db.add(ImportTemplateField(template_id=obj.id, **f.model_dump()))
    db.add(AuditLog(actor=user.username, action="create", entity_type="import_template", entity_id=str(obj.id)))
    db.commit()
    obj = db.scalars(
        select(ImportTemplate).where(ImportTemplate.id == obj.id).options(selectinload(ImportTemplate.fields))
    ).first()
    return obj


@router.put("/import-templates/{template_id}", response_model=ImportTemplateOut)
def update_template(
    template_id: int, payload: ImportTemplateIn, db: DbDep, user: User = Depends(require_roles(ROLE_MASTER))
):
    obj = db.get(ImportTemplate, template_id)
    if not obj:
        raise HTTPException(404, "模板不存在")
    obj.customer_id = payload.customer_id
    obj.name = payload.name
    obj.template_type = payload.template_type
    obj.is_active = payload.is_active
    obj.remark = payload.remark
    obj.fields.clear()
    db.flush()
    for f in payload.fields:
        db.add(ImportTemplateField(template_id=obj.id, **f.model_dump()))
    db.commit()
    obj = db.scalars(
        select(ImportTemplate).where(ImportTemplate.id == template_id).options(selectinload(ImportTemplate.fields))
    ).first()
    return obj
