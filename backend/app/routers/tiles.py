from fastapi import APIRouter, Path, Query, HTTPException
from fastapi.responses import Response
from rio_tiler.io import COGReader
from rio_tiler.colormap import cmap
import logging
import numpy as np
import os
from io import BytesIO
from PIL import Image

from app.config import TIF_FILES

logger = logging.getLogger(__name__)

router = APIRouter()

def create_empty_tile() -> Response:
    img = Image.new('RGBA', (256, 256), (0, 0, 0, 0))
    buf = BytesIO()
    img.save(buf, format='PNG')
    return Response(buf.getvalue(), media_type="image/png")

@router.get("/tiles/cog/tiles/{z}/{x}/{y}")
async def get_tile(z: int = Path(..., ge=0, le=10), x: int = Path(...), y: int = Path(...),
                   country: str = Query("china"), colormap_name: str = Query("viridis"),
                   rescale: str = Query("0,800")) -> Response:
    tif_path = TIF_FILES.get(country.lower())
    if not tif_path or not os.path.exists(tif_path):
        return create_empty_tile()

    try:
        with COGReader(tif_path) as cog:
            tile = cog.tile(x, y, z, tilesize=256)
        data = tile.data
        data = data[0] if data.shape[0] > 1 else data.squeeze(0)
        data = np.nan_to_num(data, nan=0, posinf=0, neginf=0)

        min_val, max_val = map(float, rescale.split(','))
        if max_val <= min_val:
            max_val = min_val + 1
        norm = (data - min_val) / (max_val - min_val)
        norm = np.clip(norm, 0, 1)
        gray = (norm * 255).astype(np.uint8)

        color_map = cmap.get(colormap_name) or cmap.get("viridis")
        h, w = gray.shape
        rgba = np.zeros((h, w, 4), dtype=np.uint8)
        alpha_threshold = 5

        for gray_val in range(256):
            if gray_val in color_map:
                color = color_map[gray_val]
                mask = (gray == gray_val)
                alpha = 0 if gray_val < alpha_threshold else 255
                rgba[mask] = [color[0], color[1], color[2], alpha]

        img = Image.fromarray(rgba, mode='RGBA')
        buf = BytesIO()
        img.save(buf, format='PNG')
        return Response(buf.getvalue(), media_type="image/png")
    except Exception as exc:
        # 越界/无数据瓦片：返回透明空瓦片，避免前端地图出现 404 断图
        logger.debug("tile render fallback (z=%s, x=%s, y=%s): %s", z, x, y, exc)
        return create_empty_tile()