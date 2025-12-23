from __future__ import annotations

from ..logging_config import get_logger
from datetime import datetime, date
from decimal import Decimal
from typing import List
import json
import time

from sqlmodel import Session

from ..config import ORDER_STOCK_FILE
from ..database import engine
from ..models import StockCreate, TradeCreate
from . import calendar_service, notification_service, order_service, journal_service, scan_service

WEEKDAY_MAP = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


logger = get_logger(__name__)


def execute_orders(account: str | None = None) -> None:
	logger.info("매수 주문 시작")

	if calendar_service.is_holiday_today():
		logger.info("오늘은 공휴일이므로 주문을 실행하지 않습니다.")
		return

	today_weekday_index = datetime.now().weekday()
	if today_weekday_index in [5, 6]:
		logger.info("오늘은 주말이므로 주문을 실행하지 않습니다.")
		return

	today_weekday = WEEKDAY_MAP[today_weekday_index]
	account_name, order_data = _load_order_stocks()
	effective_account = account or account_name
	order_count = 0
	order_results = []

	for target in order_data:
		if not target.get("order", False):
			logger.info("[%s] 주문 대상 아님 (order=false)", target["stock_name"])
			continue

		order_days = target.get("order_days", [])
		if order_days and today_weekday not in order_days:
			logger.info(
				"[%s] 오늘은 매수 요일이 아님 (order_days=%s)",
				target["stock_name"],
				order_days,
			)
			continue

		if order_count > 0:
			logger.info("3초 대기 중...")
			time.sleep(3)

		logger.info("[%s] 매수 주문 실행 중...", target["stock_name"])
		result = order_service.buy_stock(
			exchange_type=target["market"],
			stock_code=target["stock_code"],
			stock_name=target["stock_name"],
			quantity=target["order_quantity"],
			add_by_profit=target.get("add_by_profit", False),
			send_notification=False,
		)
		if result:
			order_results.append(result)
		order_count += 1

	if order_results:
		_send_order_summary_to_slack(order_results)

		# 체결내역 조회하여 매매일지 기록
		try:
			order_history = scan_service.get_order_history("2")  # '2' = 매수
		except Exception as e:
			logger.error("주문내역 조회 중 오류: %s", e)
			order_history = None

		if order_history:
			history_map = {item.get("ord_no"): item for item in order_history}
			for r in order_results:
				if not r.get("success"):
					continue
				ord_no = r.get("order_no")
				h = history_map.get(ord_no)
				if not h:
					logger.info("주문번호 %s에 대한 체결내역을 찾을 수 없습니다.", ord_no)
					continue
				cntr_qty = int(h.get("cntr_qty", 0))
				cntr_uv = Decimal(str(h.get("cntr_uv", 0)))
				if cntr_qty > 0:
					_record_trade_to_journal(
						account=effective_account,
						stock_code=r.get("stock_code"),
						stock_name=r.get("stock_name"),
						market=r.get("exchange_type"),
						quantity=cntr_qty,
						price=cntr_uv,
					)
				else:
					logger.info("주문번호 %s 체결수량이 0입니다. 기록하지 않습니다.", ord_no)

	logger.info("매수 주문 완료")


def _load_order_stocks() -> tuple[str, List[dict]]:
	if not ORDER_STOCK_FILE.exists():
		raise FileNotFoundError(f"주문 설정 파일을 찾을 수 없습니다: {ORDER_STOCK_FILE}")

	with ORDER_STOCK_FILE.open("r", encoding="utf-8") as f:
		data = json.load(f)
	return data.get("account_name", "기본 계좌"), data.get("stocks", [])


def _record_trade_to_journal(
	account: str,
	stock_code: str,
	stock_name: str,
	market: str,
	quantity: int,
	price: Decimal,
) -> None:
	try:
		with Session(engine) as session:
			try:
				journal_service._get_stock_by_code(stock_code, session)
			except journal_service.StockNotFoundError:
				logger.info("[%s] 종목이 매매일지에 없어 새로 등록합니다.", stock_name)
				stock_data = StockCreate(
					code=stock_code,
					name=stock_name,
					market=market,
					account=account,
				)
				journal_service.create_stock(stock_data, session)

			trade_data = TradeCreate(
				trade_date=date.today(),
				trade_type="BUY",
				quantity=quantity,
				price=price,
				memo=f"자동 매수 주문",
			)
			journal_service.create_trade(stock_code, trade_data, session)
			logger.info("[%s] 매매일지에 기록되었습니다.", stock_name)
	except Exception as e:
		logger.error("[%s] 매매일지 기록 실패: %s", stock_name, e)


def _send_order_summary_to_slack(order_results: List[dict]) -> None:
	success_count = sum(1 for r in order_results if r["success"])
	fail_count = len(order_results) - success_count

	if fail_count == 0:
		title = f"📝 매수 주문 완료 ({success_count}건 성공)"
	else:
		title = f"📝 매수 주문 결과 (성공 {success_count}건 / 실패 {fail_count}건)"

	content = (
		f"\n🕐 주문일시: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
	)

	success_results = [r for r in order_results if r["success"]]
	if success_results:
		content += "\n✅ *주문 성공*\n"
		for idx, r in enumerate(success_results, 1):
			content += f"\n[{idx}] {r['stock_name']} ({r['stock_code']})"
			content += f"\n   • 주문번호: {r['order_no']}"
			content += (
				f"\n   • 거래소: {r['exchange_type']} | 수량: {r['quantity']:,}주"
			)
			content += f"\n   • 응답: {r['message']}\n"

	fail_results = [r for r in order_results if not r["success"]]
	if fail_results:
		content += "\n❌ *주문 실패*\n"
		for idx, r in enumerate(fail_results, 1):
			content += f"\n[{idx}] {r['stock_name']} ({r['stock_code']})"
			content += f"\n   • 사유: {r['message']}\n"

	notification_service.send_slack_message(title, content)
	logger.info("주문 요약을 슬랙으로 전송했습니다. 성공 %s건 / 실패 %s건", success_count, fail_count)
