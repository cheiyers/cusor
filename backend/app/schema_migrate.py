from __future__ import annotations

from sqlalchemy import inspect, text

from app.db import engine


def ensure_schema() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    alters = {
        "materials": [("source_fields", "TEXT DEFAULT ''")],
        "bom_headers": [("source_fields", "TEXT DEFAULT ''")],
        "bom_lines": [("source_fields", "TEXT DEFAULT ''")],
        "sales_orders": [
            ("customer_name", "VARCHAR(256) DEFAULT ''"),
            ("order_date", "VARCHAR(32) DEFAULT ''"),
            ("project_name", "VARCHAR(256) DEFAULT ''"),
            ("source_sheet", "VARCHAR(128) DEFAULT ''"),
            ("header_fields", "TEXT DEFAULT ''"),
        ],
        "order_lines": [
            ("product_name", "VARCHAR(256) DEFAULT ''"),
            ("spec", "VARCHAR(512) DEFAULT ''"),
            ("unit", "VARCHAR(32) DEFAULT ''"),
            ("extra_fields", "TEXT DEFAULT ''"),
        ],
    }
    with engine.begin() as conn:
        for table, columns in alters.items():
            if table not in tables:
                continue
            existing = {col["name"] for col in inspector.get_columns(table)}
            for name, decl in columns:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {decl}"))
    inspector = inspect(engine)
