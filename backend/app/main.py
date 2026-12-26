"""ProcureAI FastAPI Main Application Entrypoint."""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MCP_DIR = PROJECT_ROOT / "mcp-server"
for p in (str(PROJECT_ROOT), str(MCP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import agents, approvals, auth, evaluations, llm_router, quotations, requests, vendors
from app.core.config import get_settings
from app.database.session import init_db

logger = logging.getLogger("procureai.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_settings().validate_production_security()
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ProcureAI — Autonomous Procurement & Vendor Intelligence API",
        version=settings.app_version,
        description="Enterprise procurement intelligence backend powered by TrueForge and procureai-mcp.",
        lifespan=lifespan,
    )

    @app.exception_handler(Exception)
    async def sanitized_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled backend exception: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router)
    app.include_router(vendors.router)
    app.include_router(requests.router)
    app.include_router(quotations.router)
    app.include_router(evaluations.router)
    app.include_router(approvals.router)
    app.include_router(agents.router)
    app.include_router(llm_router.router)

    @app.get("/healthz", tags=["Health"])
    def healthz():
        return {"status": "ok", "app": settings.app_name, "version": settings.app_version}

    frontend_dist = (PROJECT_ROOT / "frontend" / "dist").resolve()
    if frontend_dist.is_dir():
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith("api/") or full_path in {"api", "docs", "redoc", "openapi.json"}:
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (frontend_dist / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(frontend_dist):
                return FileResponse(str(candidate))
            index_file = frontend_dist / "index.html"
            if index_file.is_file():
                return FileResponse(str(index_file))
            raise HTTPException(status_code=404, detail="Frontend build not found")

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.backend_host, port=settings.backend_port, reload=False)
