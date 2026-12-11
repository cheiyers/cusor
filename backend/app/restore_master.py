from __future__ import annotations

import gzip
import shutil
import sqlite3
from pathlib import Path

from app.config import settings

PACKAGED_MASTER = Path(__file__).resolve().parents[1] / "seed_data" / "imported_master.db.gz"

DEMO_CODES = {
    "FG-STD-001",
    "SEMI-001",
    "RAW-STEEL",
    "RAW-BOLT",
    "FG-PAR-001",
    "RAW-SHEET",
    "RAW-SS",
    "RAW-AL",
}


def database_path() -> Path:
    url = settings.database_url
    if url.startswith("sqlite:///"):
        return Path(url.replace("sqlite:///", "", 1))
    return Path(__file__).resolve().parents[1] / "data" / "app.db"


def _material_codes(db_path: Path) -> list[str] | None:
    if not db_path.exists():
        return None
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute("SELECT code FROM materials").fetchall()
        return [str(row[0]) for row in rows]
    except sqlite3.Error:
        return None
    finally:
        con.close()


def needs_imported_master(db_path: Path | None = None) -> bool:
    if not PACKAGED_MASTER.exists():
        return False
    codes = _material_codes(db_path or database_path())
    if codes is None or len(codes) == 0:
        return True
    return all(code in DEMO_CODES for code in codes)


def restore_imported_master(db_path: Path | None = None, *, force: bool = False) -> bool:
    """Restore the previously imported material/BOM snapshot when local master data is missing."""
    target = db_path or database_path()
    if not PACKAGED_MASTER.exists():
        return False
    if not force and not needs_imported_master(target):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".restore.tmp")
    with gzip.open(PACKAGED_MASTER, "rb") as src, tmp.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    for suffix in ("-wal", "-shm", "-journal"):
        extra = Path(str(target) + suffix)
        if extra.exists():
            extra.unlink()
    tmp.replace(target)
    return True


def _extract_package(dest: Path) -> bool:
    if not PACKAGED_MASTER.exists():
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(PACKAGED_MASTER, "rb") as src, dest.open("wb") as dst:
        shutil.copyfileobj(src, dst)
    return True


def _has_column(con: sqlite3.Connection, table: str, column: str) -> bool:
    return any(row[1] == column for row in con.execute(f"PRAGMA table_info({table})"))


def sync_source_fields_from_package(db_path: Path | None = None) -> int:
    """Copy packaged Excel source fields onto local rows that do not have them yet."""
    target = db_path or database_path()
    if not target.exists() or not PACKAGED_MASTER.exists():
        return 0
    extracted = target.with_suffix(".source.tmp")
    if not _extract_package(extracted):
        return 0
    filled = 0
    local = sqlite3.connect(target, timeout=30)
    src = sqlite3.connect(extracted)
    try:
        if not _has_column(local, "materials", "source_fields"):
            return 0
        if not _has_column(src, "materials", "source_fields"):
            return 0
        missing = local.execute(
            "SELECT COUNT(*) FROM materials WHERE source_fields IS NULL OR source_fields = ''"
        ).fetchone()[0]
        if missing:
            rows = src.execute(
                "SELECT code, source_fields FROM materials WHERE source_fields IS NOT NULL AND source_fields != ''"
            ).fetchall()
            local.executemany(
                "UPDATE materials SET source_fields = ? WHERE code = ? AND (source_fields IS NULL OR source_fields = '')",
                [(fields, code) for code, fields in rows],
            )
            filled += len(rows)
        if _has_column(local, "bom_headers", "source_fields") and _has_column(src, "bom_headers", "source_fields"):
            header_missing = local.execute(
                "SELECT COUNT(*) FROM bom_headers WHERE source_fields IS NULL OR source_fields = ''"
            ).fetchone()[0]
            if header_missing:
                src_headers = src.execute(
                    """
                    SELECT m.code, h.version, h.source_fields, h.status
                    FROM bom_headers h
                    JOIN materials m ON m.id = h.parent_material_id
                    WHERE h.source_fields IS NOT NULL AND h.source_fields != ''
                    """
                ).fetchall()
                local_headers = local.execute(
                    """
                    SELECT h.id, m.code, h.version
                    FROM bom_headers h
                    JOIN materials m ON m.id = h.parent_material_id
                    """
                ).fetchall()
                by_key = {(code, version): hid for hid, code, version in local_headers}
                updates = []
                for code, version, fields, _status in src_headers:
                    hid = by_key.get((code, version))
                    if hid:
                        updates.append((fields, hid))
                local.executemany(
                    "UPDATE bom_headers SET source_fields = ? WHERE id = ? AND (source_fields IS NULL OR source_fields = '')",
                    updates,
                )
                filled += len(updates)
        if _has_column(local, "bom_lines", "source_fields") and _has_column(src, "bom_lines", "source_fields"):
            line_missing = local.execute(
                "SELECT COUNT(*) FROM bom_lines WHERE source_fields IS NULL OR source_fields = ''"
            ).fetchone()[0]
            if line_missing:
                src_lines = src.execute(
                    """
                    SELECT m.code, h.version, l.line_no, c.code, l.source_fields
                    FROM bom_lines l
                    JOIN bom_headers h ON h.id = l.header_id
                    JOIN materials m ON m.id = h.parent_material_id
                    JOIN materials c ON c.id = l.child_material_id
                    WHERE l.source_fields IS NOT NULL AND l.source_fields != ''
                    """
                ).fetchall()
                local_lines = local.execute(
                    """
                    SELECT l.id, m.code, h.version, l.line_no, c.code
                    FROM bom_lines l
                    JOIN bom_headers h ON h.id = l.header_id
                    JOIN materials m ON m.id = h.parent_material_id
                    JOIN materials c ON c.id = l.child_material_id
                    """
                ).fetchall()
                by_line: dict[tuple, list[int]] = {}
                for lid, pcode, version, line_no, ccode in local_lines:
                    by_line.setdefault((pcode, version, line_no, ccode), []).append(lid)
                updates = []
                for pcode, version, line_no, ccode, fields in src_lines:
                    ids = by_line.get((pcode, version, line_no, ccode)) or []
                    if ids:
                        updates.append((fields, ids.pop(0)))
                local.executemany(
                    "UPDATE bom_lines SET source_fields = ? WHERE id = ? AND (source_fields IS NULL OR source_fields = '')",
                    updates,
                )
                filled += len(updates)
        local.commit()
        return filled
    except sqlite3.Error:
        return 0
    finally:
        local.close()
        src.close()
        extracted.unlink(missing_ok=True)
