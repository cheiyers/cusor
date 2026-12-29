"""Regression: editing a calculated line must not leak old requirement snapshots."""

from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base
from app.models import BomHeader, BomLine, Material, OrderLine, SalesOrder
from app.services.bom_explode import explode_order_line, persist_explosion
from app.services.order_calc import mark_line_stale_on_edit


def test_mark_stale_clears_snapshot(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/stale.db", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    fg = Material(code="FG", name="FG", material_type="finished")
    raw = Material(code="RAW", name="RAW", material_type="raw", include_in_summary=True)
    db.add_all([fg, raw])
    db.flush()
    h = BomHeader(parent_material_id=fg.id, is_parametric=False, version="V1", status="active", is_default=True)
    db.add(h)
    db.flush()
    db.add(BomLine(header_id=h.id, line_no=10, child_material_id=raw.id, qty_fixed=2))
    order = SalesOrder(order_no="S1", status="draft_pending", source="manual", created_at=datetime.utcnow())
    db.add(order)
    db.flush()
    line = OrderLine(order_id=order.id, material_code="FG", quantity=1, status="pending")
    db.add(line)
    db.flush()

    result = explode_order_line(db, line)
    assert result.success
    persist_explosion(db, line, result)
    db.flush()
    assert line.snapshot is not None
    assert line.status == "success"

    mark_line_stale_on_edit(db, line)
    db.flush()
    assert line.status == "stale"
    assert line.snapshot is None
    db.commit()
    db.close()
