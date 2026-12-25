# -*- coding: utf-8 -*-
"""AI Agent router — answers questions about population & economy on this platform.

Endpoints (prefix /api/v1/ai):
    POST /chat      — [login] single-turn or multi-turn chat
    GET  /config    — [login] return model name + greeting (for the chat UI)
    GET  /health    — public health probe (reports whether the API key is set)

The agent is intentionally constrained:
    * The system prompt (app.config.AI_SYSTEM_PROMPT) restricts its scope to
      this platform's data, pages, and to population/economy concepts.
    * It refuses unrelated questions and directs users to existing pages
      instead of fabricating numbers.
    * Conversation history is kept **per user** in memory (no DB persistence)
      so the agent can do follow-up clarification, but the window is capped by
      AI_HISTORY_MAX_TURNS to bound memory growth.

DashScope (Alibaba Qwen) exposes an OpenAI-compatible Chat Completions endpoint;
we call it via stdlib urllib wrapped in asyncio.to_thread to avoid blocking
the event loop and to avoid pulling in an extra HTTP dependency.
"""

import asyncio
import json
import logging
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from typing import Any, Deque, Dict, List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.config import (
    AI_API_KEY,
    AI_BASE_URL,
    AI_CHAT_MODEL,
    AI_HISTORY_MAX_TURNS,
    AI_MAX_TOKENS,
    AI_REQUEST_TIMEOUT,
    AI_SYSTEM_PROMPT,
    AI_TEMPERATURE,
)
from app.dependencies import get_current_user, get_optional_user
from app.models.auth import User
from app.services.ai_lookup import lookup_facts
from app.utils.exceptions import AuthException
from app.utils.response import success_response

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai", tags=["AI Agent"])


# --------------------------------------------------------------------------- #
# In-memory conversation history (per user, bounded)
# --------------------------------------------------------------------------- #
# Keyed by uid. Each entry is {"role": "user"|"assistant", "content": "..."}.
# Only the most recent AI_HISTORY_MAX_TURNS * 2 messages are retained per user.
_user_history: Dict[int, Deque[dict]] = defaultdict(
    lambda: deque(maxlen=AI_HISTORY_MAX_TURNS * 2)
)


def _history_for(uid: int) -> List[dict]:
    """Return the user's recent conversation as a plain list (oldest -> newest)."""
    return list(_user_history[uid])


def _append_history(uid: int, role: str, content: str) -> None:
    """Append a message to the user's history (drops oldest when window full)."""
    _user_history[uid].append({"role": role, "content": content})


def clear_user_history(uid: int) -> int:
    """Drop the in-memory conversation for a user. Returns # of messages dropped."""
    n = len(_user_history[uid])
    _user_history[uid].clear()
    return n


# --------------------------------------------------------------------------- #
# Request / Response models
# --------------------------------------------------------------------------- #
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000,
                         description="用户提问内容（最长 2000 字符）")
    # If true, the server ignores in-memory history and treats this as a fresh
    # turn (frontend "clear chat" button sets this). The user's message is
    # still recorded so follow-ups work.
    reset: bool = Field(False, description="是否清空历史并开始新对话")


class ChatResponseData(BaseModel):
    reply: str
    model: str
    history_length: int = Field(..., description="当前用户保留的历史消息数（含本轮）")


# --------------------------------------------------------------------------- #
# DashScope (OpenAI-compatible) call helper
# --------------------------------------------------------------------------- #
def _call_dashscope_sync(messages: List[dict]) -> str:
    """Synchronously call the DashScope chat-completions endpoint.

    Returns the assistant's text reply. Raises AuthException on failure so
    the global handler returns a unified JSON error.
    """
    if not AI_API_KEY:
        raise AuthException(msg="AI 服务未配置 API Key", code=500)

    url = AI_BASE_URL.rstrip("/") + "/chat/completions"
    payload = {
        "model": AI_CHAT_MODEL,
        "messages": messages,
        "temperature": AI_TEMPERATURE,
        "max_tokens": AI_MAX_TOKENS,
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {AI_API_KEY}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=AI_REQUEST_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:500]
        logger.warning("DashScope HTTP %s: %s", e.code, body)
        # 401/403 => key problem; 429 => rate limited; else => upstream error
        if e.code in (401, 403):
            raise AuthException(msg="AI 服务鉴权失败，请检查 API Key", code=502)
        if e.code == 429:
            raise AuthException(msg="AI 服务请求过于频繁，请稍后重试", code=429)
        raise AuthException(msg=f"AI 服务异常（{e.code}）", code=502)
    except urllib.error.URLError as e:
        logger.warning("DashScope URLError: %s", e)
        raise AuthException(msg="AI 服务网络异常，请稍后重试", code=502)
    except Exception as e:
        logger.exception("DashScope call failed")
        raise AuthException(msg="AI 服务调用失败", code=502)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        logger.error("DashScope returned non-JSON: %s", raw[:500])
        raise AuthException(msg="AI 服务返回格式异常", code=502)

    # OpenAI-compatible shape: choices[0].message.content
    choices = data.get("choices") or []
    if not choices or not isinstance(choices, list):
        raise AuthException(msg="AI 服务未返回有效回复", code=502)
    msg = choices[0].get("message") or {}
    content = (msg.get("content") or "").strip()
    if not content:
        raise AuthException(msg="AI 服务返回空回复", code=502)
    return content


# --------------------------------------------------------------------------- #
# Guest rate limiting (unauthenticated callers, e.g. mini-program users)
# --------------------------------------------------------------------------- #
GUEST_RATE_LIMIT = 20    # max requests per IP
GUEST_RATE_WINDOW = 600  # sliding window in seconds
_guest_rate: Dict[str, List[float]] = defaultdict(list)


def _check_guest_rate(ip: str) -> None:
    now = time.time()
    hits = [t for t in _guest_rate[ip] if now - t < GUEST_RATE_WINDOW]
    if len(hits) >= GUEST_RATE_LIMIT:
        raise AuthException(msg="提问过于频繁，请稍后再试", code=429)
    hits.append(now)
    _guest_rate[ip] = hits


# --------------------------------------------------------------------------- #
# 1. Chat
# --------------------------------------------------------------------------- #
@router.post("/chat")
async def chat(
    request: Request,
    body: ChatRequest,
    current_user: Optional[User] = Depends(get_optional_user),
) -> dict[str, Any]:
    """Single/multi-turn chat with the constrained AI agent.

    The agent only answers questions about this platform's data and
    population/economy topics; other questions are politely refused by the
    system prompt. Conversation history is kept per user in memory so the
    agent can do follow-up clarification.

    Guests (no login) are allowed with a per-IP sliding-window rate limit;
    their history is keyed by IP instead of uid.
    """
    message = body.message.strip()
    if not message:
        raise AuthException(msg="消息不能为空", code=400)

    if current_user is not None:
        key = current_user.uid
    else:
        ip = request.client.host if request.client else "unknown"
        _check_guest_rate(ip)
        key = f"guest:{ip}"

    if body.reset:
        clear_user_history(key)

    # Build the message list for the upstream call: system prompt + history
    # + the current user message.
    messages: List[dict] = [{"role": "system", "content": AI_SYSTEM_PROMPT}]
    if current_user is None:
        # 游客（微信小程序端）：页面指引使用小程序页面名，勿提网页端页面
        messages.append({
            "role": "system",
            "content": (
                "当前用户来自微信小程序「数见08」。小程序内可用页面："
                "首页（核心指标与资讯）、数据洞察（全国趋势与分省排行）、"
                "预测分析（分省指标预测与全国GDP预测）、省份对比、普查资料、"
                "我的（收藏/反馈/关于）。指引用户时只使用这些页面名称，"
                "不要提及网页端的页面或功能（如人口趋势洞察、全球对比等）。"
            ),
        })
    messages.extend(_history_for(key))
    # 精确数据问题（国家+年份+指标）：先查平台数据集，把查到的数值作为
    # grounding 消息注入，模型据此直接给出准确值并引导用户查看更多信息。
    facts = await asyncio.to_thread(lookup_facts, message)
    if facts:
        messages.append({"role": "system", "content": facts})
    messages.append({"role": "user", "content": message})

    # Run the blocking HTTP call in a worker thread so the event loop is not
    # held while DashScope is responding.
    try:
        reply = await asyncio.to_thread(_call_dashscope_sync, messages)
    except AuthException:
        raise
    except Exception:
        logger.exception("Unexpected AI call failure")
        raise AuthException(msg="AI 服务调用失败", code=502)

    # Record both sides of the turn for future follow-ups.
    _append_history(key, "user", message)
    _append_history(key, "assistant", reply)

    return success_response(
        msg="success",
        data={
            "reply": reply,
            "model": AI_CHAT_MODEL,
            "history_length": len(_user_history[key]),
        },
    )


# --------------------------------------------------------------------------- #
# 2. Config (for the chat UI)
# --------------------------------------------------------------------------- #
@router.get("/config")
async def get_agent_config(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Return agent metadata for the frontend chat UI."""
    return success_response(data={
        "model": AI_CHAT_MODEL,
        "greeting": (
            "你好！我是本平台的 AI 数据助手。可以问我人口与经济相关的问题，例如："
            "怎么对比中国和印度的人口趋势？什么是 TFR？怎么预测 GDP 增长率？"
            "也可以让我告诉你去哪个页面查数据。"
        ),
        "max_input_length": 2000,
    })


# --------------------------------------------------------------------------- #
# 3. Clear history
# --------------------------------------------------------------------------- #
@router.delete("/history")
async def clear_history(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Clear the current user's in-memory conversation history."""
    dropped = clear_user_history(current_user.uid)
    return success_response(msg=f"已清空 {dropped} 条历史消息")


# --------------------------------------------------------------------------- #
# 4. Public health probe
# --------------------------------------------------------------------------- #
@router.get("/health")
async def health() -> dict[str, Any]:
    """Public health check — does NOT require login.

    Reports whether the AI agent is configured. Used by the landing page to
    decide whether to show the chat entry.
    """
    return success_response(data={
        "configured": bool(AI_API_KEY),
        "model": AI_CHAT_MODEL,
    })
