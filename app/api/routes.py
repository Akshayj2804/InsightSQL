# app/api/routes.py
"""
FastAPI routes. Single endpoint that wraps query_pipeline.py — thin
layer, no business logic here, just request/response handling.
"""

import logging
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.query_pipeline import run_query_pipeline

logger = logging.getLogger(__name__)
router = APIRouter()


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500, description="Natural language question")


class QueryResponse(BaseModel):
    question: str
    sql: str | None
    answer: str | None
    row_count: int
    attempts: int
    success: bool


@router.post("/query", response_model=QueryResponse)
def query(request: QueryRequest) -> QueryResponse:
    logger.info(f"Received question: {request.question!r}")
    result = run_query_pipeline(request.question)

    return QueryResponse(
        question=result.question,
        sql=result.sql,
        answer=result.answer,
        row_count=result.row_count,
        attempts=result.attempts,
        success=result.success,
    )


@router.get("/health")
def health_check() -> dict:
    return {"status": "ok"}