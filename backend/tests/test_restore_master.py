import gzip
import sqlite3
from pathlib import Path

from app.restore_master import PACKAGED_MASTER, needs_imported_master, restore_imported_master


def _write_materials(path: Path, codes: list[str]) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE materials (code TEXT)")
    con.executemany("INSERT INTO materials(code) VALUES (?)", [(c,) for c in codes])
    con.commit()
    con.close()


def test_packaged_master_contains_imported_rows():
    assert PACKAGED_MASTER.exists()
    raw = Path("/tmp/imported_master_check.db")
    with gzip.open(PACKAGED_MASTER, "rb") as src, raw.open("wb") as dst:
        dst.write(src.read())
    con = sqlite3.connect(raw)
    assert con.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 18552
    assert con.execute("SELECT COUNT(*) FROM bom_headers").fetchone()[0] == 6453
    assert con.execute("SELECT COUNT(*) FROM bom_lines").fetchone()[0] == 104637
    assert con.execute("SELECT id FROM materials WHERE code = 'HL34073B'").fetchone()
    con.close()


def test_restore_when_database_missing_or_demo_only(tmp_path):
    missing = tmp_path / "missing.db"
    assert needs_imported_master(missing)
    assert restore_imported_master(missing)
    con = sqlite3.connect(missing)
    assert con.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 18552
    con.close()

    demo = tmp_path / "demo.db"
    _write_materials(demo, ["FG-STD-001", "RAW-STEEL"])
    assert needs_imported_master(demo)
    assert restore_imported_master(demo)
    con = sqlite3.connect(demo)
    assert con.execute("SELECT COUNT(*) FROM bom_headers").fetchone()[0] == 6453
    con.close()

    custom = tmp_path / "custom.db"
    _write_materials(custom, ["CUSTOM-001"])
    assert not needs_imported_master(custom)
    assert not restore_imported_master(custom)
    con = sqlite3.connect(custom)
    assert con.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 1
    con.close()
