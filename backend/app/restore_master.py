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
