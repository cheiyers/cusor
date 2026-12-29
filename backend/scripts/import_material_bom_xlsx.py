#!/usr/bin/env python3
"""Import 基本物料 + BOM单 from Excel as standard (non-parametric) BOMs."""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

import json

from openpyxl import load_workbook
from sqlalchemy import delete, select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.schema_migrate import ensure_schema  # noqa: E402
from app.source_fields import MATERIAL_HEADERS, cell_text  # noqa: E402
from app.models import (  # noqa: E402
    BomHeader,
    BomLine,
    Material,
    OrderLine,
    OrderLineParam,
    RequirementDetail,
    RequirementSnapshot,
    RequirementSummaryLine,
    SalesOrder,
)


BOM_SOURCE_HEADERS = [
    "组别代码",
    "BOM单号",
    "组件父阶",
    "顺序号",
    "物料代码",
    "物料名称",
    "规格型号",
    "物料类型",
    "辅助属性",
    "基本单位",
    "基本用量",
    "单位",
    "用量",
    "费用",
    "损耗率",
    "使用状态",
    "发料仓库",
    "备注",
    "审核状态",
    "1级组件子阶",
    "2级组件子阶",
    "3级组件子阶",
    "4级组件子阶",
    "5级组件子阶",
    "6级组件子阶",
    "7级组件子阶",
    "层级深度",
    "是否含下级",
    "死循环",
]


def row_fields(headers: list[str], row: tuple) -> dict:
    data = {}
    for idx, name in enumerate(headers):
        data[name] = cell_text(row[idx] if idx < len(row) else None)
    return data


def map_material_type(attr: str | None, is_bom_parent: bool) -> tuple[str, bool, bool]:
    """Return (material_type, is_purchasable, include_in_summary)."""
    a = (attr or "").strip()
    if a == "外购":
        return "raw", True, True
    if is_bom_parent:
        # 有 BOM 结构的自制/组装件
        if a == "组装件":
            return "semi", True, True
        return "finished", False, False
    # 无 BOM：作为叶子需求件（可汇总）
    if a == "组装件":
        return "semi", True, True
    if a == "自制":
        return "semi", True, True
    return "raw", True, True


def clear_transactional_and_master(db) -> None:
    """Remove orders and master materials/BOMs before full reload."""
    for model in (
        RequirementDetail,
        RequirementSummaryLine,
        RequirementSnapshot,
        OrderLineParam,
        OrderLine,
        SalesOrder,
        BomLine,
        BomHeader,
        Material,
    ):
        db.execute(delete(model))
    db.commit()


def import_xlsx(path: Path, *, replace: bool = True) -> dict:
    print(f"Loading workbook: {path}")
    wb = load_workbook(path, data_only=True, read_only=True)

    # ---- pass 1: collect BOM parents ----
    print("Scanning BOM parents...")
    bom_ws = wb["BOM单"]
    parent_codes: set[str] = set()
    # bom_no -> meta for header
    bom_meta: dict[str, dict] = {}
    # bom_no -> list of child tuples (line_no, child_code, qty, remark, source_fields)
    bom_children: dict[str, list[tuple[int, str, float, str, str]]] = defaultdict(list)
    parent_of_bom: dict[str, str] = {}

    for row in bom_ws.iter_rows(min_row=2, values_only=True):
        bom_no = row[1]
        parent = row[2]
        seq = row[3]
        mat = row[4]
        name = row[5] or ""
        spec = row[6] or ""
        unit = row[11] or row[9] or "PCS"
        qty = row[12] if row[12] is not None else row[10]
        use_status = row[15]
        audit = row[18]
        remark = row[17] or ""
        if not bom_no or not mat:
            continue
        bom_no = str(bom_no).strip()
        mat = str(mat).strip()
        parent_s = str(parent).strip() if parent else ""

        if parent_s and mat == parent_s and seq is None:
            parent_codes.add(mat)
            parent_of_bom[bom_no] = mat
            bom_meta[bom_no] = {
                "parent_code": mat,
                "name": str(name),
                "spec": str(spec) if spec else "",
                "unit": str(unit) if unit else "PCS",
                "use_status": str(use_status) if use_status else "",
                "audit": str(audit) if audit else "",
                "remark": str(remark) if remark else "",
                "source_fields": json.dumps(row_fields(BOM_SOURCE_HEADERS, row), ensure_ascii=False),
            }
            continue

        if seq is None:
            continue
        try:
            line_no = int(seq)
        except (TypeError, ValueError):
            line_no = 10
        try:
            q = float(qty)
        except (TypeError, ValueError):
            q = 0.0
        bom_children[bom_no].append(
            (line_no, mat, q, str(remark) if remark else "", json.dumps(row_fields(BOM_SOURCE_HEADERS, row), ensure_ascii=False))
        )

    print(f"  BOM headers: {len(bom_meta)}, parents: {len(parent_codes)}, child lines: {sum(len(v) for v in bom_children.values())}")

    # ---- pass 2: materials ----
    print("Reading materials...")
    mat_ws = wb["基本物料"]
    materials: list[dict] = []
    seen: set[str] = set()
    for row in mat_ws.iter_rows(min_row=2, values_only=True):
        code = row[0]
        if not code:
            continue
        code = str(code).strip()
        if code in seen:
            continue
        seen.add(code)
        attr = str(row[5]).strip() if row[5] else ""
        mtype, purch, summary = map_material_type(attr, code in parent_codes)
        unit = str(row[7]).strip() if row[7] else "PCS"
        materials.append(
            {
                "code": code,
                "name": str(row[1] or code),
                "spec": str(row[3] or ""),
                "unit": unit or "PCS",
                "material_type": mtype,
                "is_purchasable": purch,
                "include_in_summary": summary if mtype != "raw" else True,
                "status": "active",
                "remark": str(row[17] or ""),
                "source_fields": json.dumps(row_fields(MATERIAL_HEADERS, row), ensure_ascii=False),
            }
        )
    # ensure all parent/child codes exist (already verified, but safe)
    print(f"  materials: {len(materials)}")

    wb.close()

    Base.metadata.create_all(bind=engine)
    ensure_schema()
    db = SessionLocal()
    try:
        if replace:
            print("Clearing existing materials / BOMs / orders...")
            clear_transactional_and_master(db)

        print("Inserting materials...")
        db.bulk_insert_mappings(Material, materials)
        db.commit()

        # map code -> id
        print("Building material id map...")
        code_to_id = dict(db.execute(select(Material.code, Material.id)).all())

        # choose default bom per parent
        by_parent: dict[str, list[str]] = defaultdict(list)
        for bom_no, meta in bom_meta.items():
            by_parent[meta["parent_code"]].append(bom_no)

        def score(bom_no: str) -> tuple:
            m = bom_meta[bom_no]
            return (
                1 if m["use_status"] == "使用" else 0,
                1 if m["audit"] == "已审核" else 0,
                bom_no,
            )

        default_bom: set[str] = set()
        for _parent, nos in by_parent.items():
            preferred = [n for n in nos if bom_meta[n]["use_status"] == "使用"] or nos
            best = sorted(preferred, key=score, reverse=True)[0]
            default_bom.add(best)

        print("Inserting BOM headers...")
        headers: list[dict] = []
        for bom_no, meta in bom_meta.items():
            pid = code_to_id.get(meta["parent_code"])
            if not pid:
                continue
            is_default = bom_no in default_bom
            # 默认 BOM 必须 active，否则无法被展开引擎选中
            if meta["use_status"] == "未使用" and not is_default:
                status = "inactive"
            elif meta["audit"] == "未审核" and not is_default:
                status = "changing"
            elif is_default or meta["use_status"] != "未使用":
                status = "active"
            else:
                status = "inactive"
            headers.append(
                {
                    "parent_material_id": pid,
                    "is_parametric": False,
                    "version": bom_no,
                    "effective_date": None,
                    "status": status,
                    "is_default": is_default,
                    "remark": meta["remark"] or meta["name"],
                    "source_fields": meta.get("source_fields") or "",
                }
            )
        db.bulk_insert_mappings(BomHeader, headers)
        db.commit()

        # map (parent_id, version) -> header id
        print("Building BOM header id map...")
        header_rows = db.execute(
            select(BomHeader.id, BomHeader.parent_material_id, BomHeader.version)
        ).all()
        # also need parent code: version is bom_no unique enough
        bom_no_to_header_id = {version: hid for hid, _pid, version in header_rows}

        print("Inserting BOM lines...")
        lines: list[dict] = []
        skipped = 0
        for bom_no, children in bom_children.items():
            hid = bom_no_to_header_id.get(bom_no)
            if not hid:
                skipped += len(children)
                continue
            for line_no, child_code, qty, remark, source in children:
                cid = code_to_id.get(child_code)
                if not cid:
                    skipped += 1
                    continue
                lines.append(
                    {
                        "header_id": hid,
                        "line_no": line_no,
                        "child_material_id": cid,
                        "qty_type": "fixed",
                        "qty_fixed": qty,
                        "qty_formula": "",
                        "enable_formula": "",
                        "remark": remark,
                        "source_fields": source,
                    }
                )
                if len(lines) >= 5000:
                    db.bulk_insert_mappings(BomLine, lines)
                    db.commit()
                    lines.clear()
        if lines:
            db.bulk_insert_mappings(BomLine, lines)
            db.commit()

        from sqlalchemy import func

        mat_count = db.scalar(select(func.count()).select_from(Material))
        bom_count = db.scalar(select(func.count()).select_from(BomHeader))
        line_count = db.scalar(select(func.count()).select_from(BomLine))
        default_count = db.scalar(
            select(func.count()).select_from(BomHeader).where(BomHeader.is_default.is_(True))
        )

        stats = {
            "materials": mat_count,
            "bom_headers": bom_count,
            "bom_lines": line_count,
            "default_boms": default_count,
            "skipped_child_lines": skipped,
        }
        print("Import done:", stats)
        return stats
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("xlsx", type=Path)
    parser.add_argument("--keep-existing", action="store_true", help="Do not clear existing master data")
    args = parser.parse_args()
    if not args.xlsx.exists():
        raise SystemExit(f"File not found: {args.xlsx}")
    import_xlsx(args.xlsx, replace=not args.keep_existing)


if __name__ == "__main__":
    main()
