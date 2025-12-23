from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

# 로깅 설정을 애플리케이션의 가장 초반에 적용합니다.
# 이유: 다른 모듈이 import될 때(예: auth_service) 모듈 수준에서 로거를 생성하고 초기 로그를 남길 수 있으므로,
# 로깅 구성을 최대한 빨리 적용해야 로그 포맷/핸들러가 일관되게 적용됩니다.
from .logging_config import get_logger, setup_logging
setup_logging()
logger = get_logger(__name__)

from .api.router import router
from .config import get_settings
from .schedulers.jobs import ScheduleRunner


schedule_runner = ScheduleRunner()


@asynccontextmanager
async def lifespan(app: FastAPI):
	logger.info("Starting StockBot application...")
	schedule_runner.start()
	logger.info("Schedule runner started")
	try:
		yield
	finally:
		logger.info("Shutting down StockBot application...")
		schedule_runner.stop()
		logger.info("Schedule runner stopped")


settings = get_settings()

app = FastAPI(
	title="StockBot",
	description="FastAPI 기반 자동 주문 및 지수 알림 서비스",
	version="1.0.0",
	lifespan=lifespan,
)

app.include_router(router)


@app.get("/", tags=["health"])
def root() -> dict:
	logger.info("Health check endpoint called")
	return {"message": "Stockbot is running.", "securities_company_url": settings.url_securities_company}
