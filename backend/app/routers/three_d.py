import json
import os
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.config import THREE_D_DATA_FILE as DATA_PATH, POPULATION_SCALE
from app.utils.response import success_response

router = APIRouter()

@router.get("/data")
def get_data() -> Any:
    if not os.path.exists(DATA_PATH):
        return JSONResponse(content={"error": "数据文件不存在"}, status_code=500)
    with open(DATA_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    # three_d.json 由 prepare_three_d_data.py 从 population_medium.csv 生成，
    # 其中 Population 字段保持 CSV 原始单位“千人”。此处统一乘以 POPULATION_SCALE
    # 转换为“人”，与 /api/population、/api/attribute-series 等端点保持一致，
    # 避免前端 formatNum 把千人误当成人导致显示偏小 1000 倍。
    for records in data.values():
        for rec in records:
            if "Population" in rec:
                rec["Population"] = rec["Population"] * POPULATION_SCALE
    return success_response(data=data)