# -*- coding: utf-8 -*-
"""City Future Lab -- data detective ("数据侦探") endpoints.

    GET  /api/lab/detective/health  fact-base status + AI availability
    GET  /api/lab/detective/facts   retrieve grounded facts for a question
    POST /api/lab/detective/ask     grounded RAG answer
"""
import logging

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.lab import detective
from app.utils.exceptions import AuthException
from app.utils.response import success_response

logger = logging.getLogger(__name__)
router = APIRouter()


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=200)


@router.get("/health")
def get_health() -> dict[str, Any]:
    """Fact-base size, retrieval mode and whether chat is configured."""
    try:
        data = detective.store_status()
    except Exception:
        logger.exception("detective store status failed")
        raise HTTPException(status_code=500, detail="事实库暂不可用，请稍后重试")
    return success_response(data=data)


@router.get("/facts")
def get_facts(q: str = Query(..., min_length=1, max_length=200)) -> dict[str, Any]:
    """Preview which facts would ground a question (no LLM call)."""
    try:
        facts = detective.search(q.strip())
    except Exception:
        logger.exception("detective retrieval failed")
        raise HTTPException(status_code=500, detail="检索失败，请稍后重试")
    return success_response(data={"question": q.strip(), "facts": facts})


@router.post("/ask")
def post_ask(req: AskRequest) -> dict[str, Any]:
    """Retrieve facts, generate a grounded answer, apply the leak guard."""
    try:
        data = detective.answer(req.question)
    except AuthException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        logger.exception("detective answer failed")
        raise HTTPException(status_code=502, detail="侦探暂时无法作答，请稍后重试")
    return success_response(data=data)
