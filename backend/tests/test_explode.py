import os
from pathlib import Path

os.environ["DATABASE_URL"] = f"sqlite:///{Path('/tmp/test_bom.db')}"

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db import Base
from app.models import BomHeader, BomLine, Material, OrderLine, OrderLineParam, SalesOrder
from app.services.bom_explode import build_summary, explode_order_line, persist_explosion


def setup_module():
    Path("/tmp/test_bom.db").unlink(missing_ok=True)


def _session():
    engine = create_engine("sqlite:////tmp/test_bom.db", connect_args={"check_same_thread": False})
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


def test_standard_multilevel_and_summary():
    db: Session = _session()
    fg = Material(code="FG1", name="FG", material_type="finished", unit="PCS")
    semi = Material(code="SEMI1", name="SEMI", material_type="semi", unit="PCS", include_in_summary=True)
    raw = Material(code="RAW1", name="RAW", material_type="raw", unit="KG", include_in_summary=True)
    db.add_all([fg, semi, raw])
    db.flush()
    h1 = BomHeader(parent_material_id=fg.id, is_parametric=False, version="V1", status="active", is_default=True)
    db.add(h1)
    db.flush()
    db.add(BomLine(header_id=h1.id, line_no=10, child_material_id=semi.id, qty_fixed=2))
    h2 = BomHeader(parent_material_id=semi.id, is_parametric=False, version="V1", status="active", is_default=True)
    db.add(h2)
    db.flush()
    db.add(BomLine(header_id=h2.id, line_no=10, child_material_id=raw.id, qty_fixed=3))
    order = SalesOrder(order_no="T1", status="draft_pending", source="manual")
    db.add(order)
    db.flush()
    line = OrderLine(order_id=order.id, line_no=10, material_code="FG1", quantity=2, status="pending")
    db.add(line)
    db.flush()

    result = explode_order_line(db, line)
    assert result.success
    # qty: FG=2, SEMI=4, RAW=12
    by_code = {d.material_code: d.quantity for d in result.details if not d.skipped}
    assert by_code["SEMI1"] == 4
    assert by_code["RAW1"] == 12
    summary = build_summary(result.details, include_semi=True)
    assert summary["RAW1"]["quantity"] == 12
    assert summary["SEMI1"]["quantity"] == 4
    persist_explosion(db, line, result)
    db.commit()
    assert line.status == "success"
    db.close()


def test_parametric_condition():
    db: Session = _session()
    fg = Material(code="FGP", name="FGP", material_type="finished")
    sheet = Material(code="SHEET", name="SHEET", material_type="raw", include_in_summary=True)
    ss = Material(code="SS", name="SS", material_type="raw", include_in_summary=True)
    al = Material(code="AL", name="AL", material_type="raw", include_in_summary=True)
    db.add_all([fg, sheet, ss, al])
    db.flush()
    h = BomHeader(parent_material_id=fg.id, is_parametric=True, version="V1", status="active", is_default=True)
    db.add(h)
    db.flush()
    db.add_all(
        [
            BomLine(header_id=h.id, line_no=10, child_material_id=sheet.id, qty_type="formula", qty_formula="长度*宽度"),
            BomLine(
                header_id=h.id,
                line_no=20,
                child_material_id=ss.id,
                qty_fixed=1,
                enable_formula='IF(材质="不锈钢",1,0)',
            ),
            BomLine(
                header_id=h.id,
                line_no=30,
                child_material_id=al.id,
                qty_fixed=1,
                enable_formula='IF(材质="铝合金",1,0)',
            ),
        ]
    )
    order = SalesOrder(order_no="T2", status="draft_pending", source="manual")
    db.add(order)
    db.flush()
    line = OrderLine(order_id=order.id, material_code="FGP", quantity=1, status="pending", param_raw="")
    db.add(line)
    db.flush()
    db.add_all(
        [
            OrderLineParam(order_line_id=line.id, param_code="长度", param_value="2"),
            OrderLineParam(order_line_id=line.id, param_code="宽度", param_value="3"),
            OrderLineParam(order_line_id=line.id, param_code="材质", param_value="不锈钢"),
        ]
    )
    db.flush()
    # reload params
    line = db.scalars(select(OrderLine).where(OrderLine.id == line.id)).first()
    db.refresh(line)
    result = explode_order_line(db, line)
    assert result.success, result.failure_reason
    active = {d.material_code: d for d in result.details if d.level > 0}
    assert active["SHEET"].quantity == 6
    assert active["SS"].skipped is False
    assert active["AL"].skipped is True
    db.close()
