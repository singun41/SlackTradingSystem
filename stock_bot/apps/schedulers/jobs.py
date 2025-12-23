from __future__ import annotations

import logging
import threading
import time
import schedule

from ..services import (
	auth_service,
	calendar_service,
	index_service,
	order_executor,
)


logger = logging.getLogger(__name__)


def configure_jobs() -> None:
	logger.info("=== Stock Bot 스케줄 초기화 ===")
	schedule.clear()
	weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday"]

	for day in weekdays:
		# 매수 로직 실행
		getattr(schedule.every(), day).at("11:55").do(order_executor.execute_orders)

		# 주요 지수 알림 전송
		getattr(schedule.every(), day).at("09:05").do(index_service.send_korea_indices_to_slack)
		getattr(schedule.every(), day).at("12:30").do(index_service.send_korea_indices_to_slack)
		getattr(schedule.every(), day).at("15:35").do(index_service.send_korea_indices_to_slack)

	# 주식 잔고 알림 전송 -> api를 호출할 때만 보이도록 변경함.
	# times = ["09:05", "12:30", "15:35", "20:05"]
	# for day in weekdays:
	# 	for time_str in times:
	# 		getattr(schedule.every(), day).at(time_str).do(index_service.send_stock_balance_to_slack)

	# 액세스 토큰 폐기
	for day in weekdays:
		getattr(schedule.every(), day).at("20:05").do(auth_service.revoke_access_token)

	# 미국 주요 지수 알림 전송
	us_index_send_days = ["tuesday", "wednesday", "thursday", "friday", "saturday"]
	for day in us_index_send_days:
		getattr(schedule.every(), day).at("07:00").do(index_service.send_major_indices_to_slack)

	schedule.every().monday.at("07:00").do(_refresh_holidays)


def _refresh_holidays() -> None:
	"""공휴일 데이터를 최신 상태로 유지하기 위한 잡."""
	from datetime import datetime

	now = datetime.now()
	try:
		calendar_service.save_holidays_to_file(now.year, now.month)
		logger.info("공휴일 데이터가 주기적으로 갱신되었습니다.")
	except Exception as exc:
		logger.error("공휴일 데이터 갱신 실패: %s", exc)


class ScheduleRunner:
	def __init__(self) -> None:
		self._thread: threading.Thread | None = None
		self._stop_event = threading.Event()

	def start(self) -> None:
		if self._thread and self._thread.is_alive():
			return
		configure_jobs()
		self._stop_event.clear()
		self._thread = threading.Thread(target=self._run, daemon=True)
		self._thread.start()
		logger.info("스케줄러가 시작되었습니다.")

	def stop(self) -> None:
		if not self._thread:
			return
		self._stop_event.set()
		self._thread.join(timeout=5)
		self._thread = None
		logger.info("스케줄러가 종료되었습니다.")

	def _run(self) -> None:
		logger.info("스케줄러 루프 실행 중...")
		while not self._stop_event.is_set():
			schedule.run_pending()
			time.sleep(1)
