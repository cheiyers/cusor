import hashlib
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api import auth, boms, customers, export_templates, master_import, materials, orders, params
from app.config import settings
from app.db import Base, engine
from app.restore_master import restore_imported_master, sync_source_fields_from_package
from app.schema_migrate import ensure_schema
from app.seed import seed
from app.db import SessionLocal
from app.seed_orders import ensure_order_field_defaults, remove_reference_order_import
from app.services.export_map import ensure_default_export_templates

Path(settings.database_url.replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True)

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = ROOT / "frontend" / "dist"
# Lets the launcher tell this folder's service from another copy. Must match scripts/launch.py.
INSTANCE_ID = hashlib.sha256(str(ROOT).encode("utf-8")).hexdigest()[:12]

app = FastAPI(title=settings.app_name, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins + ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api")
app.include_router(materials.router, prefix="/api")
app.include_router(params.router, prefix="/api")
app.include_router(boms.router, prefix="/api")
app.include_router(customers.router, prefix="/api")
app.include_router(orders.router, prefix="/api")
app.include_router(export_templates.router, prefix="/api")
app.include_router(master_import.router, prefix="/api")


@app.on_event("startup")
def on_startup() -> None:
    if restore_imported_master():
        engine.dispose()
        print("已恢复此前导入的物料和 BOM 主数据。")
    Base.metadata.create_all(bind=engine)
    ensure_schema()
    filled = sync_source_fields_from_package()
    if filled:
        print(f"已补齐物料/BOM 源表字段 {filled} 条。")
    seed()
    ensure_order_field_defaults()
    db = SessionLocal()
    try:
        ensure_default_export_templates(db)
    finally:
        db.close()
    removed = remove_reference_order_import()
    if removed:
        print(f"已移除仅供参考的客户订单导入数据 {removed} 张。")


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "instance": INSTANCE_ID,
        "frontend_bundled": FRONTEND_DIST.exists(),
    }


# Windows may map .js to text/plain. Browsers then refuse to run the module,
# the login form never gets its script, and clicking 登录 does nothing useful.
MEDIA_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".html": "text/html; charset=utf-8",
    ".ico": "image/x-icon",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".map": "application/json",
}


def dist_file(path: Path, *, cache: bool) -> FileResponse:
    media_type = MEDIA_TYPES.get(path.suffix.lower())
    headers = {"Cache-Control": "public, max-age=31536000, immutable"} if cache else {"Cache-Control": "no-store"}
    return FileResponse(path, media_type=media_type, headers=headers)


def safe_dist_path(relative: str) -> Path | None:
    candidate = (FRONTEND_DIST / relative).resolve()
    root = FRONTEND_DIST.resolve()
    if candidate != root and root not in candidate.parents:
        return None
    return candidate


# Serve built SPA for one-process LAN deployment when frontend/dist exists.
if FRONTEND_DIST.exists():

    @app.get("/")
    def spa_index():
        return dist_file(FRONTEND_DIST / "index.html", cache=False)

    @app.get("/assets/{asset_path:path}")
    def spa_asset(asset_path: str):
        candidate = safe_dist_path(f"assets/{asset_path}")
        if candidate is None or not candidate.is_file():
            raise HTTPException(status_code=404, detail="前端资源不存在，请重新启动以加载最新页面")
        return dist_file(candidate, cache=True)

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = safe_dist_path(full_path)
        if candidate is not None and candidate.is_file():
            return dist_file(candidate, cache=candidate.suffix.lower() != ".html")
        if full_path.startswith("assets/"):
            raise HTTPException(status_code=404, detail="前端资源不存在，请重新启动以加载最新页面")
        return dist_file(FRONTEND_DIST / "index.html", cache=False)
