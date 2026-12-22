# -*- coding: utf-8 -*-
"""深度学习驱动的数据自动下载与更新模块。

面向"中国城市未来模拟器"第二阶段模型训练的省级人口/经济数据管线，覆盖：

1. 多数据源采集（国家统计局"国家数据"平台 easyquery 接口、经管之家《中国
   省级综合数据库》Excel 导入、南京信息工程大学姜彤团队格点数据归档）；
2. 学习型智能调度（更新频率/重要性/网络状况 + 历史样本训练的排序模型）；
3. 增量下载（ETag/Last-Modified、载荷哈希、行级哈希、水位线）；
4. 多源融合（省名标准化、单位与口径归一、来源优先级、冲突检测、修订留痕）；
5. 数据质量监控（规则校验 + IsolationForest + 自编码器异常检测）；
6. DuckDB + Parquet 分层存储（bronze/silver/gold）与特征工程；
7. 全流程运行日志（DuckDB 表 + JSONL 双写，可追溯）。

统一入口::

    from app.services.data_pipeline import run_pipeline, is_pipeline_running
    summary = run_pipeline(trigger="manual")
"""

from .pipeline import run_pipeline, is_pipeline_running, current_run_id

__all__ = ["run_pipeline", "is_pipeline_running", "current_run_id"]
