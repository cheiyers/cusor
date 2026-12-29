from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.api.deps import DbDep
from app.models import AuditLog, User
from app.security import ROLE_MASTER, require_roles

router = APIRouter(prefix="/master", tags=["master-import"])


@router.post("/import-xlsx")
async def import_master_xlsx(
    db: DbDep,
    user: User = Depends(require_roles(ROLE_MASTER)),
    file: UploadFile = File(...),
    replace: bool = True,
):
    """Import 基本物料 + BOM单 workbook. All BOMs stored as standard unless later edited."""
    suffix = Path(file.filename or "upload.xlsx").suffix.lower()
    if suffix not in {".xlsx", ".xlsm"}:
        raise HTTPException(400, "请上传 .xlsx 文件")
    content = await file.read()
    if len(content) > 200 * 1024 * 1024:
        raise HTTPException(400, "文件过大（限制 200MB）")

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    try:
        import sys

        backend_root = Path(__file__).resolve().parents[2]
        if str(backend_root) not in sys.path:
            sys.path.insert(0, str(backend_root))
        from scripts.import_material_bom_xlsx import import_xlsx

        # Importer opens its own SessionLocal
        db.rollback()
        stats = import_xlsx(tmp_path, replace=replace)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"导入失败: {exc}") from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    db.add(
        AuditLog(
            actor=user.username,
            action="import_master_xlsx",
            entity_type="master",
            entity_id="",
            detail=str(stats),
        )
    )
    db.commit()
    return {"ok": True, "stats": stats}
