# -*- coding: utf-8 -*-
"""HTML 清洗工具 — 社区用户内容的 XSS 防护。

白名单策略：
    * 白名单内的标签原样保留（位置不变）；
    * 危险标签（script/style/iframe 等）连同内容整段删除；
    * 其余未知标签只剥标签、保留文字；
    * 事件属性（``on*``）与 ``javascript:`` 伪协议一律移除。
"""

import re

_ALLOWED_TAG_NAMES = frozenset(
    {
        "br",
        "strong",
        "em",
        "b",
        "i",
        "u",
        "code",
        "pre",
        "blockquote",
        "span",
        "div",
        "p",
        "ul",
        "ol",
        "li",
        "a",
        "img",
        "hr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
    }
)

# 危险标签：连同内部内容一起删除
_BLOCK_TAGS = re.compile(
    r"<(script|style|iframe|object|embed|form|textarea|button)\b[^>]*>.*?</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
# 未闭合的危险标签：只删标签，避免残留可执行标签
_BLOCK_TAGS_UNCLOSED = re.compile(
    r"<(script|style|iframe|object|embed|form|textarea|button)\b[^>]*>",
    re.IGNORECASE,
)
# 事件属性 onload= / onerror= / onclick= 等
_EVENT_ATTR = re.compile(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.IGNORECASE)
# javascript: 伪协议（href/src）
_JS_URL = re.compile(
    r"\b(href|src)\s*=\s*(\"javascript:[^\"]*\"|'javascript:[^']*'|javascript:[^\s>]+)",
    re.IGNORECASE,
)
_TAG = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>")


def sanitize_html(text: str) -> str:
    """清洗用户内容中的 HTML，保留白名单标签、剔除危险内容。

    Args:
        text: 原始用户输入内容。

    Returns:
        清洗后的文本；空输入原样返回。
    """
    if not text:
        return text

    text = _BLOCK_TAGS.sub("", text)
    text = _BLOCK_TAGS_UNCLOSED.sub("", text)
    text = _EVENT_ATTR.sub("", text)
    text = _JS_URL.sub("", text)

    def _keep_if_allowed(match: "re.Match[str]") -> str:
        return match.group(0) if match.group(1).lower() in _ALLOWED_TAG_NAMES else ""

    return _TAG.sub(_keep_if_allowed, text).strip()
