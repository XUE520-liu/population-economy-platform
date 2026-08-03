# -*- coding: utf-8 -*-
"""FastAPI application entry point for the Population & Economic Data Analysis Platform.

This module wires every domain router (population, predict, economy, 3D, tiles)
into a single application served on one port (8000). The frontend static files
are served directly from ``/`` so that all pages share the same origin as the
API — no CORS, no second port.

Run from the ``backend/`` directory::

    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
"""

import os
import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import FRONTEND_DIR, TEST_RESULTS_DIR, HOST, PORT
from app.routers import population, predict, economy, tiles, three_d

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="人口与经济数据分析平台", version="1.0.0")

# Same-origin frontend serving makes CORS unnecessary in production, but the
# middleware is kept so dev servers / external tools are not blocked.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --------------------------------------------------------------------------- #
# Routers
# --------------------------------------------------------------------------- #
# population & predict share the /api prefix (their paths are disjoint);
# economy is namespaced under /api/economy; 3D under /api/3d; tiles at root.
app.include_router(population.router, prefix="/api", tags=["population"])
app.include_router(predict.router, prefix="/api", tags=["predict"])
app.include_router(economy.router, prefix="/api/economy", tags=["economy"])
app.include_router(tiles.router, tags=["tiles"])
app.include_router(three_d.router, prefix="/api/3d", tags=["3d"])


# --------------------------------------------------------------------------- #
# Auxiliary routes (must be registered before the catch-all StaticFiles mount)
# --------------------------------------------------------------------------- #
@app.get("/favicon.ico", response_class=Response)
async def favicon():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<circle cx="50" cy="50" r="45" fill="#3498db"/>'
        '<text x="50" y="65" font-size="40" text-anchor="middle" fill="white">🌍</text>'
        '</svg>'
    )
    return Response(content=svg, media_type="image/svg+xml")


@app.get("/download/{filename}")
async def download_file(filename: str):
    """Serve generated test-result artifacts (charts, reports) from test_results/."""
    file_path = os.path.join(TEST_RESULTS_DIR, filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="文件不存在")
    return FileResponse(file_path, media_type="application/octet-stream", filename=filename)


# --------------------------------------------------------------------------- #
# Frontend static files — mounted last so it never shadows API routes.
# html=True serves index.html for "/" and directory requests.
# --------------------------------------------------------------------------- #
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="static")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=HOST, port=PORT, reload=True)
