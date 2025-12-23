from __future__ import annotations

from fastapi import APIRouter
from ..logging_config import get_logger

from .stocks import router as stocks_router

router = APIRouter()
router.include_router(stocks_router)


logger = get_logger(__name__)


@router.get("/health", tags=["health"])
def health_check() -> dict:
  logger.info("API router health check")
  return {"status": "ok"}
