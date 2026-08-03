import json
import os
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.config import THREE_D_DATA_FILE as DATA_PATH

router = APIRouter()

@router.get("/data")
def get_data():
    if not os.path.exists(DATA_PATH):
        return JSONResponse(content={"error": "数据文件不存在"}, status_code=500)
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data