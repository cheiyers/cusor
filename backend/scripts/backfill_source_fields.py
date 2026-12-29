#!/usr/bin/env python3
"""Fill source_fields on an existing database from the original Excel workbook."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.schema_migrate import ensure_schema  # noqa: E402
from app.source_fields import MATERIAL_HEADERS, cell_text  # noqa: E402
from scripts.import_material_bom_xlsx import BOM_SOURCE_HEADERS, row_fields  # noqa: E402


def backfill(xlsx: Path, db_path: Path) -> dict:
    ensure_schema()
    wb = load_workbook(xlsx, data_only=True, read_only=True)
    materials = []
    seen: set[str] = set()
    for row in wb["基本物料"].iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        code = str(row[0]).strip()
        if code in seen:
            continue
        seen.add(code)
        materials.append((json.dumps(row_fields(MATERIAL_HEADERS, row), ensure_ascii=False), code))

    headers = []
    lines = []
    for row in wb["BOM单"].iter_rows(min_row=2, values_only=True):
        bom_no = row[1]
        parent = row[2]
        seq = row[3]
        mat = row[4]
        if not bom_no or not mat:
            continue
        bom_no = str(bom_no).strip()
        mat = str(mat).strip()
        parent_s = str(parent).strip() if parent else ""
        fields = json.dumps(row_fields(BOM_SOURCE_HEADERS, row), ensure_ascii=False)
        if parent_s and mat == parent_s and seq is None:
            headers.append(
                (
                    fields,
                    str(row[15] or ""),
                    str(row[18] or ""),
                    bom_no,
                    mat,
                )
            )
            continue
        if seq is None:
            continue
        try:
            line_no = int(seq)
        except (TypeError, ValueError):
            line_no = 10
        lines.append((fields, bom_no, line_no, mat))
    wb.close()

    con = sqlite3.connect(db_path)
    con.execute("PRAGMA foreign_keys=OFF")
    con.executemany("UPDATE materials SET source_fields = ? WHERE code = ?", materials)

    header_rows = con.execute(
        """
        SELECT h.id, h.version, m.code, h.is_default, h.status
        FROM bom_headers h
        JOIN materials m ON m.id = h.parent_material_id
        """
    ).fetchall()
    by_header = {(version, code): (hid, is_default, status) for hid, version, code, is_default, status in header_rows}
    header_updates = []
    status_updates = []
    for fields, use_status, audit, bom_no, parent_code in headers:
        hit = by_header.get((bom_no, parent_code))
        if not hit:
            continue
        hid, is_default, status = hit
        header_updates.append((fields, hid))
        if status in {"active", "inactive"}:
            if use_status == "未使用" and not is_default:
                next_status = "inactive"
            elif audit == "未审核" and not is_default:
                next_status = "changing"
            else:
                next_status = status
            if next_status != status:
                status_updates.append((next_status, hid))
    con.executemany("UPDATE bom_headers SET source_fields = ? WHERE id = ?", header_updates)
    if status_updates:
        con.executemany("UPDATE bom_headers SET status = ? WHERE id = ?", status_updates)

    line_rows = con.execute(
        """
        SELECT l.id, h.version, l.line_no, c.code
        FROM bom_lines l
        JOIN bom_headers h ON h.id = l.header_id
        JOIN materials c ON c.id = l.child_material_id
        """
    ).fetchall()
    by_line: dict[tuple, list[int]] = {}
    for lid, version, line_no, code in line_rows:
        by_line.setdefault((version, line_no, code), []).append(lid)
    line_updates = []
    for fields, bom_no, line_no, code in lines:
        ids = by_line.get((bom_no, line_no, code))
        if not ids:
            continue
        line_updates.append((fields, ids.pop(0)))
    con.executemany("UPDATE bom_lines SET source_fields = ? WHERE id = ?", line_updates)
    con.commit()
    stats = {
        "materials": con.execute("SELECT COUNT(*) FROM materials WHERE source_fields != ''").fetchone()[0],
        "headers": con.execute("SELECT COUNT(*) FROM bom_headers WHERE source_fields != ''").fetchone()[0],
        "lines": con.execute("SELECT COUNT(*) FROM bom_lines WHERE source_fields != ''").fetchone()[0],
        "changing": con.execute("SELECT COUNT(*) FROM bom_headers WHERE status = 'changing'").fetchone()[0],
        "inactive": con.execute("SELECT COUNT(*) FROM bom_headers WHERE status = 'inactive'").fetchone()[0],
        "active": con.execute("SELECT COUNT(*) FROM bom_headers WHERE status = 'active'").fetchone()[0],
    }
    con.close()
    return stats


if __name__ == "__main__":
    xlsx = Path(sys.argv[1])
    db = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "app.db"
    print(backfill(xlsx, db))
