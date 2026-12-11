from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import OrderLine, SalesOrder
from app.schema_migrate import ensure_schema
from app.services.import_orders import import_excel
from app.services.order_fields import ensure_order_fields

BUSINESS_ORDERS = Path(__file__).resolve().parents[1] / "seed_data" / "business_orders.xlsx"


def seed_business_orders() -> int:
    ensure_schema()
    db = SessionLocal()
    try:
        ensure_order_fields(db)
        existing = db.scalar(select(func.count()).select_from(SalesOrder).where(SalesOrder.source == "business_import")) or 0
        if existing or not BUSINESS_ORDERS.exists():
            db.commit()
            return 0
        content = BUSINESS_ORDERS.read_bytes()
        import_excel(
            db,
            content,
            source="standard_import",
            template_id=None,
            actor="system",
            source_name="business_import",
        )
        db.commit()
        return db.scalar(select(func.count()).select_from(OrderLine).join(SalesOrder).where(SalesOrder.source == "business_import")) or 0
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
