# -*- coding: utf-8 -*-
"""社区服务对外门面 — 聚合各职责模块的公共导出。

原 1221 行的单体 ``service.py`` 已按职责拆分为以下模块：

    sanitize.py     HTML 清洗（XSS 防护）
    posts.py        帖子：创建 / 详情 / 列表 / 软删除
    comments.py     评论：三级嵌套的创建 / 查询 / 软删除
    interactions.py 互动：点赞、收藏
    reports.py      举报：提交 / 评审团投票 / 管理员处置与处罚
    users.py        用户：社区档案统计、拉黑管理

本文件仅做 re-export，保留 ``from app.services.community.service import X``
的历史导入路径可用；新代码请直接从上述职责模块导入。
"""

from app.services.community.comments import CommentService
from app.services.community.interactions import InteractionService
from app.services.community.posts import PostService
from app.services.community.reports import ReportService
from app.services.community.sanitize import sanitize_html
from app.services.community.users import BlockService, UserService

__all__ = [
    "sanitize_html",
    "PostService",
    "CommentService",
    "InteractionService",
    "ReportService",
    "BlockService",
    "UserService",
]
