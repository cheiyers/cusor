from __future__ import annotations

from sqlalchemy import delete, select

from app.db import SessionLocal
from app.models import Customer, OrderLine, OrderLineParam, RequirementDetail, RequirementSnapshot, RequirementSummaryLine, SalesOrder
from app.schema_migrate import ensure_schema
from app.services.order_fields import ensure_order_fields


def ensure_order_field_defaults() -> None:
    ensure_schema()
    db = SessionLocal()
    try:
        ensure_order_fields(db)
        db.commit()
    finally:
        db.close()


def remove_reference_order_import() -> int:
    """Remove order rows that were imported only as a field reference."""
    db = SessionLocal()
    try:
        orders = list(db.scalars(select(SalesOrder).where(SalesOrder.source == "business_import")).all())
        if not orders:
            return 0
        order_ids = [order.id for order in orders]
        line_ids = list(db.scalars(select(OrderLine.id).where(OrderLine.order_id.in_(order_ids))).all())
        if line_ids:
            snapshot_ids = list(
                db.scalars(select(RequirementSnapshot.id).where(RequirementSnapshot.order_line_id.in_(line_ids))).all()
            )
            if snapshot_ids:
                db.execute(delete(RequirementDetail).where(RequirementDetail.snapshot_id.in_(snapshot_ids)))
                db.execute(delete(RequirementSummaryLine).where(RequirementSummaryLine.snapshot_id.in_(snapshot_ids)))
                db.execute(delete(RequirementSnapshot).where(RequirementSnapshot.id.in_(snapshot_ids)))
            db.execute(delete(OrderLineParam).where(OrderLineParam.order_line_id.in_(line_ids)))
            db.execute(delete(OrderLine).where(OrderLine.id.in_(line_ids)))
        db.execute(delete(SalesOrder).where(SalesOrder.id.in_(order_ids)))
        db.flush()
        used_customer_ids = {
            cid for cid in db.scalars(select(SalesOrder.customer_id).where(SalesOrder.customer_id.is_not(None))).all()
        }
        for customer in db.scalars(select(Customer).where(Customer.id >= 3)).all():
            if customer.id not in used_customer_ids and customer.code == customer.name:
                db.delete(customer)
        db.commit()
        return len(order_ids)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
