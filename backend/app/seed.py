from __future__ import annotations

from sqlalchemy import func, select

from app.db import Base, SessionLocal, engine
from app.models import (
    BomHeader,
    BomLine,
    Customer,
    ImportTemplate,
    ImportTemplateField,
    Material,
    ParamDef,
    User,
)
from app.security import ROLE_CLERK, ROLE_MASTER, ROLE_VIEWER, hash_password


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if not db.scalars(select(User).where(User.username == "admin")).first():
            db.add_all(
                [
                    User(
                        username="admin",
                        hashed_password=hash_password("admin123"),
                        display_name="主数据管理员",
                        role=ROLE_MASTER,
                    ),
                    User(
                        username="clerk",
                        hashed_password=hash_password("clerk123"),
                        display_name="接单员",
                        role=ROLE_CLERK,
                    ),
                    User(
                        username="viewer",
                        hashed_password=hash_password("viewer123"),
                        display_name="只读用户",
                        role=ROLE_VIEWER,
                    ),
                ]
            )

        def ensure_param(code: str, name: str) -> None:
            if not db.scalars(select(ParamDef).where(ParamDef.code == code)).first():
                db.add(ParamDef(code=code, name=name, data_type="number" if code != "材质" else "text"))

        ensure_param("长度", "长度")
        ensure_param("宽度", "宽度")
        ensure_param("密度", "密度")
        ensure_param("材质", "材质")

        material_count = db.scalar(select(func.count()).select_from(Material)) or 0
        # 已有正式主数据时，不再灌入演示物料/BOM，避免污染
        if material_count == 0:
            def ensure_material(**kwargs) -> Material:
                obj = db.scalars(select(Material).where(Material.code == kwargs["code"])).first()
                if obj:
                    return obj
                obj = Material(**kwargs)
                db.add(obj)
                db.flush()
                return obj

            fg = ensure_material(code="FG-STD-001", name="标准成品A", material_type="finished", unit="PCS", include_in_summary=False)
            semi = ensure_material(
                code="SEMI-001", name="半成品组件", material_type="semi", unit="PCS", include_in_summary=True
            )
            raw1 = ensure_material(code="RAW-STEEL", name="钢材", material_type="raw", unit="KG", include_in_summary=True)
            raw2 = ensure_material(code="RAW-BOLT", name="螺栓", material_type="raw", unit="PCS", include_in_summary=True)
            fg_p = ensure_material(
                code="FG-PAR-001", name="参数化成品B", material_type="finished", unit="PCS", include_in_summary=False
            )
            raw_sheet = ensure_material(
                code="RAW-SHEET", name="板材", material_type="raw", unit="M2", include_in_summary=True
            )
            raw_ss = ensure_material(
                code="RAW-SS", name="不锈钢附件", material_type="raw", unit="PCS", include_in_summary=True
            )
            raw_al = ensure_material(
                code="RAW-AL", name="铝合金附件", material_type="raw", unit="PCS", include_in_summary=True
            )

            if not db.scalars(select(BomHeader).where(BomHeader.parent_material_id == fg.id)).first():
                h = BomHeader(
                    parent_material_id=fg.id,
                    is_parametric=False,
                    version="V1",
                    status="active",
                    is_default=True,
                    remark="标准多层样例",
                )
                db.add(h)
                db.flush()
                db.add_all(
                    [
                        BomLine(header_id=h.id, line_no=10, child_material_id=semi.id, qty_type="fixed", qty_fixed=1),
                        BomLine(header_id=h.id, line_no=20, child_material_id=raw2.id, qty_type="fixed", qty_fixed=4),
                    ]
                )
                h2 = BomHeader(
                    parent_material_id=semi.id,
                    is_parametric=False,
                    version="V1",
                    status="active",
                    is_default=True,
                )
                db.add(h2)
                db.flush()
                db.add(BomLine(header_id=h2.id, line_no=10, child_material_id=raw1.id, qty_type="fixed", qty_fixed=2.5))

            if not db.scalars(select(BomHeader).where(BomHeader.parent_material_id == fg_p.id)).first():
                hp = BomHeader(
                    parent_material_id=fg_p.id,
                    is_parametric=True,
                    version="V1",
                    status="active",
                    is_default=True,
                    remark="参数化样例",
                )
                db.add(hp)
                db.flush()
                db.add_all(
                    [
                        BomLine(
                            header_id=hp.id,
                            line_no=10,
                            child_material_id=raw_sheet.id,
                            qty_type="formula",
                            qty_formula="长度*宽度*密度",
                        ),
                        BomLine(
                            header_id=hp.id,
                            line_no=20,
                            child_material_id=raw_ss.id,
                            qty_type="fixed",
                            qty_fixed=1,
                            enable_formula='IF(材质="不锈钢",1,0)',
                        ),
                        BomLine(
                            header_id=hp.id,
                            line_no=30,
                            child_material_id=raw_al.id,
                            qty_type="fixed",
                            qty_fixed=1,
                            enable_formula='IF(材质="铝合金",1,0)',
                        ),
                    ]
                )

        cust = db.scalars(select(Customer).where(Customer.code == "C001")).first()
        if not cust:
            cust = Customer(code="C001", name="示例客户")
            db.add(cust)
            db.flush()
            tmpl = ImportTemplate(customer_id=cust.id, name="客户C001映射", template_type="customer_map")
            db.add(tmpl)
            db.flush()
            db.add_all(
                [
                    ImportTemplateField(template_id=tmpl.id, system_field="customer_name", excel_header="Customer"),
                    ImportTemplateField(template_id=tmpl.id, system_field="customer_order_no", excel_header="PO"),
                    ImportTemplateField(template_id=tmpl.id, system_field="material_code", excel_header="Item"),
                    ImportTemplateField(template_id=tmpl.id, system_field="quantity", excel_header="Qty"),
                    ImportTemplateField(
                        template_id=tmpl.id, system_field="param_raw", excel_header="Params", is_param_column=True
                    ),
                ]
            )
            cust.default_template_id = tmpl.id

        db.commit()
        print("Seed completed.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()