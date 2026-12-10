from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import AuditLog, OrderLine, SalesOrder
from app.services.bom_explode import explode_order_line, persist_explosion


def confirm_and_calculate(db: Session, order: SalesOrder, *, actor: str, line_ids: list[int] | None = None) -> SalesOrder:
    lines = list(order.lines)
    if line_ids:
        id_set = set(line_ids)
        lines = [l for l in lines if l.id in id_set]

    calculable = [l for l in lines if l.status in {"pending", "failed", "stale", "success"}]
    # skip invalid
    skipped_invalid = [l for l in lines if l.status == "invalid"]

    if len(calculable) > settings.max_confirm_lines:
        raise ValueError(f"单次确认行数超过 {settings.max_confirm_lines}")

    order.status = "calculating"
    db.flush()

    success = 0
    failed = 0
    for line in calculable:
        # clear previous snapshot via persist
        result = explode_order_line(db, line)
        persist_explosion(db, line, result)
        if result.success:
            success += 1
        else:
            failed += 1

    order.calculated_at = datetime.utcnow()
    if success and not failed:
        order.status = "calc_all_success"
    elif success and failed:
        order.status = "calc_partial"
    else:
        order.status = "calc_all_failed"

    detail = f"success={success}, failed={failed}, skipped_invalid={len(skipped_invalid)}"
    db.add(
        AuditLog(
            actor=actor,
            action="confirm_calculate",
            entity_type="sales_order",
            entity_id=str(order.id),
            detail=detail,
        )
    )
    db.flush()
    return order


def mark_line_stale_on_edit(line: OrderLine) -> None:
    if line.status in {"success", "failed"}:
        line.status = "stale"
        line.failure_code = ""
        line.failure_reason = "行数据已修改，待重算"
