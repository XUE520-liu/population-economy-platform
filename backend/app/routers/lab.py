# -*- coding: utf-8 -*-
"""实验室（Lab）路由聚合入口。

各子域仍保留独立的实现模块，但对外只暴露一个 router：main.py 只需要
import 并 include 一次，避免每条子路由都在入口文件里重复注册。
"""
from fastapi import APIRouter

from app.routers import (
    lab_age,
    lab_anomaly,
    lab_data,
    lab_detective,
    lab_explain,
    lab_forecast,
    lab_signal,
)

router = APIRouter()

# 人口实验室基础数据（/api/lab/...）
router.include_router(lab_data.router, tags=["lab-data"])
router.include_router(lab_forecast.router, prefix="/forecast", tags=["lab-forecast"])
router.include_router(lab_explain.router, prefix="/explain", tags=["lab-explain"])
router.include_router(lab_age.router, prefix="/age", tags=["lab-age"])
router.include_router(lab_anomaly.router, prefix="/anomaly", tags=["lab-anomaly"])
router.include_router(lab_detective.router, prefix="/detective", tags=["lab-detective"])
router.include_router(lab_signal.router, prefix="/signal", tags=["lab-signal"])
