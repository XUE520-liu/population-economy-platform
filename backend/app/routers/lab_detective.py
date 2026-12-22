# -*- coding: utf-8 -*-
"""City Future Lab -- data detective ("数据侦探") endpoints.

    GET  /api/lab/detective/health  fact-base status + AI availability
    GET  /api/lab/detective/facts   retrieve grounded facts for a question
    POST /api/lab/detective/ask     grounded RAG answer
"""
import logging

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
def get_health():
    """Fact-base size, retrieval mode and whether chat is configured."""
    try:
        data = detective.store_status()
    except Exception as exc:
        logger.exception("detective store status failed")
        raise HTTPException(status_code=500, detail=f"事实库不可用: {exc}")
    return success_response(data=data)


@router.get("/facts")
def get_facts(q: str = Query(..., min_length=1, max_length=200)):
    """Preview which facts would ground a question (no LLM call)."""
    try:
        facts = detective.search(q.strip())
    except Exception as exc:
        logger.exception("detective retrieval failed")
        raise HTTPException(status_code=500, detail=f"检索失败: {exc}")
    return success_response(data={"question": q.strip(), "facts": facts})


@router.post("/ask")
def post_ask(req: AskRequest):
    """Retrieve facts, generate a grounded answer, apply the leak guard."""
    try:
        data = detective.answer(req.question)
    except AuthException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("detective answer failed")
        raise HTTPException(status_code=502, detail=f"侦探暂时无法作答: {exc}")
    return success_response(data=data)
