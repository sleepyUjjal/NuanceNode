"""Serve the built React frontend from FastAPI so one container is the whole app."""

import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


def _resolve_web_dir() -> Optional[Path]:
    """Find the built frontend (dist) directory, or None when it is absent."""
    candidates: list[Path] = []
    configured = (os.getenv("WEB_DIR") or "").strip()
    if configured:
        candidates.append(Path(configured))
    candidates.append(Path(__file__).resolve().parent / "web")
    candidates.append(Path(__file__).resolve().parents[1] / "frontend" / "dist")

    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


def _api_prefixes(app: FastAPI) -> set[str]:
    """First path segments owned by the backend: API routes, docs, and mounts."""
    prefixes: set[str] = set()
    for route in app.routes:
        path = getattr(route, "path", "") or ""
        segments = [segment for segment in path.split("/") if segment]
        if not segments or segments[0].startswith("{"):
            continue
        prefixes.add(segments[0].lower())
    return prefixes


def attach_spa(app: FastAPI) -> None:
    """Mount the SPA's assets and a catch-all fallback. Call after all API routes."""
    web_dir = _resolve_web_dir()
    if web_dir is None:
        return

    assets_dir = web_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    reserved_prefixes = _api_prefixes(app)

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        first_segment = full_path.split("/", 1)[0].lower()
        if first_segment in reserved_prefixes:
            raise HTTPException(status_code=404, detail="Not Found")

        candidate = (web_dir / full_path).resolve()
        if web_dir in candidate.parents and candidate.is_file():
            return FileResponse(candidate)

        return FileResponse(web_dir / "index.html")
