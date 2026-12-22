# -*- coding: utf-8 -*-
"""进程内共享的数据集加载入口。

人口 CSV 与两种格式的经济 CSV 由多个路由/服务模块共同消费。此前各模块
各自调用 ``pd.read_csv``，既重复占用内存，也让单位换算口径容易分叉。
这里提供唯一的加载入口，并按进程缓存（``lru_cache``）。

约定：返回的 DataFrame 是共享缓存，**调用方必须 ``.copy()`` 后再修改**
（筛选、类型转换、单位换算等），否则会污染其他模块看到的数据。
"""
from functools import lru_cache

import pandas as pd

from app.config import ECONOMY_FILE, POPULATION_FILE


@lru_cache(maxsize=1)
def load_population_raw() -> pd.DataFrame:
    """加载联合国 WPP 人口 CSV（原始口径：人口类字段单位为千人）。"""
    df = pd.read_csv(POPULATION_FILE, encoding="utf-8", low_memory=False)
    df.columns = df.columns.str.strip()
    return df


@lru_cache(maxsize=1)
def load_economy_raw() -> pd.DataFrame:
    """加载长格式经济 CSV（一行 = 国家-年份，列为各指标）。"""
    df = pd.read_csv(ECONOMY_FILE, encoding="utf-8")
    df.columns = df.columns.str.strip()
    if "economy" in df.columns:
        df = df.rename(columns={"economy": "iso_code"})
    return df
