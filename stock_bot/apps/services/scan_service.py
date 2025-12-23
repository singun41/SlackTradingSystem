from __future__ import annotations

from ..logging_config import get_logger
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional
import requests

from ..config import get_settings
from . import auth_service, notification_service

logger = get_logger(__name__)
Host = get_settings().url_securities_company


@dataclass(slots=True)
class StockBalance:
	cur_prc: str
	stk_cd: str
	stk_nm: str
	rmnd_qty: str
	buy_uv: str
	buy_wght: str
	evltv_prft: str
	prft_rt: str
	evlt_amt: str
	evlt_wght: str

	@classmethod
	def from_json(cls, json_data: dict) -> "StockBalance":
		return cls(
			cur_prc=json_data.get("cur_prc", ""),
			stk_cd=json_data.get("stk_cd", ""),
			stk_nm=json_data.get("stk_nm", ""),
			rmnd_qty=json_data.get("rmnd_qty", ""),
			buy_uv=json_data.get("buy_uv", ""),
			buy_wght=json_data.get("buy_wght", ""),
			evltv_prft=json_data.get("evltv_prft", ""),
			prft_rt=json_data.get("prft_rt", ""),
			evlt_amt=json_data.get("evlt_amt", ""),
			evlt_wght=json_data.get("evlt_wght", ""),
		)


@dataclass(slots=True)
class BalanceResponse:
	dt: str
	tot_buy_amt: str
	tot_evlt_amt: str
	tot_evltv_prft: str
	tot_prft_rt: str
	dbst_bal: str
	day_stk_asst: str
	buy_wght: str
	day_bal_rt: List[StockBalance]
	return_code: int
	return_msg: str

	@classmethod
	def from_json(cls, json_data: dict) -> "BalanceResponse":
		day_bal_rt = [
			StockBalance.from_json(item) for item in json_data.get("day_bal_rt", [])
		] if json_data.get("day_bal_rt") else []

		return cls(
			dt=json_data.get("dt", ""),
			tot_buy_amt=json_data.get("tot_buy_amt", ""),
			tot_evlt_amt=json_data.get("tot_evlt_amt", ""),
			tot_evltv_prft=json_data.get("tot_evltv_prft", ""),
			tot_prft_rt=json_data.get("tot_prft_rt", ""),
			dbst_bal=json_data.get("dbst_bal", ""),
			day_stk_asst=json_data.get("day_stk_asst", ""),
			buy_wght=json_data.get("buy_wght", ""),
			day_bal_rt=day_bal_rt,
			return_code=json_data.get("return_code", -1),
			return_msg=json_data.get("return_msg", ""),
		)


@dataclass(slots=True)
class OrderBookResponse:
	bid_req_base_tm: str
	sel_fpr_req: str
	sel_fpr_bid: str
	buy_fpr_bid: str
	buy_fpr_req: str
	tot_sel_req: str
	tot_buy_req: str
	return_code: int
	return_msg: str

	@classmethod
	def from_json(cls, json_data: dict) -> "OrderBookResponse":
		return cls(
			bid_req_base_tm=json_data.get("bid_req_base_tm", ""),
			sel_fpr_req=json_data.get("sel_fpr_req", ""),
			sel_fpr_bid=json_data.get("sel_fpr_bid", ""),
			buy_fpr_bid=json_data.get("buy_fpr_bid", ""),
			buy_fpr_req=json_data.get("buy_fpr_req", ""),
			tot_sel_req=json_data.get("tot_sel_req", ""),
			tot_buy_req=json_data.get("tot_buy_req", ""),
			return_code=json_data.get("return_code", -1),
			return_msg=json_data.get("return_msg", ""),
		)


def get_stock_balance() -> Optional[BalanceResponse]:
	token_response = auth_service.get_access_token()
	if not token_response:
		logger.error("토큰을 가져올 수 없습니다.")
		return None

	url = Host + "/api/dostk/acnt"
	headers = {
		"Content-Type": "application/json;charset=UTF-8",
		"Authorization": f"Bearer {token_response.token}",
		"api-id": "ka01690",
	}

	params = {"qry_dt": datetime.now().strftime("%Y%m%d")}
	response = requests.post(url, headers=headers, json=params)
	logger.info("잔고 조회 응답 코드: %s", response.status_code)

	if response.status_code == 200:
		return BalanceResponse.from_json(response.json())

	logger.error("잔고 조회 실패: %s", response.text)
	return None


def get_stock_balance_by_code(stock_code: str) -> Optional[StockBalance]:
	balance_response = get_stock_balance()
	if not balance_response:
		return None

	for stock in balance_response.day_bal_rt:
		if stock.stk_cd == stock_code:
			return stock
	return None


def get_order_book(stock_code: str) -> None:
	token_response = auth_service.get_access_token()
	if not token_response:
		logger.error("토큰을 가져올 수 없습니다.")
		return

	url = Host + "/api/dostk/mrkcond"
	headers = {
		"Content-Type": "application/json;charset=UTF-8",
		"Authorization": f"Bearer {token_response.token}",
		"api-id": "ka10004",
	}

	params = {"stk_cd": stock_code}
	response = requests.post(url, headers=headers, json=params)
	logger.info("호가 조회 응답 코드: %s", response.status_code)

	if response.status_code != 200:
		logger.error("호가 조회 실패: %s", response.text)
		return

	order_book = OrderBookResponse.from_json(response.json())
	logger.info("\n=== 종목코드 %s 호가 조회 결과 ===", stock_code)
	logger.info("기준시각: %s", order_book.bid_req_base_tm)

	if order_book.sel_fpr_bid != "0":
		logger.info(
			"\n매도 최우선 호가: %s원", f"{int(order_book.sel_fpr_bid):,}"
		)
		logger.info(
			"매도 최우선 호가 수량: %s주", f"{int(order_book.sel_fpr_req):,}"
		)

	if order_book.buy_fpr_bid != "0":
		logger.info(
			"\n매수 최우선 호가: %s원", f"{int(order_book.buy_fpr_bid):,}"
		)
		logger.info(
			"매수 최우선 호가 수량: %s주", f"{int(order_book.buy_fpr_req):,}"
		)

	if order_book.tot_sel_req != "0" or order_book.tot_buy_req != "0":
		logger.info(
			"\n총 매도 호가 잔량: %s주", f"{int(order_book.tot_sel_req):,}"
		)
		logger.info(
			"총 매수 호가 잔량: %s주", f"{int(order_book.tot_buy_req):,}"
		)

	logger.info("\n응답 메시지: %s", order_book.return_msg)


# 잔고 조회 전용 함수
def send_stock_balance_to_slack() -> bool:
	balance_response = get_stock_balance()
	if not balance_response:
		return notification_service.send_slack_message("❌ 잔고 조회 실패", "잔고 정보를 가져올 수 없습니다.")

	title = "📊 주식 잔고 조회 결과"
	content = f"""
🕐 조회일시: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
📅 기준일자: {balance_response.dt}
💰 총 매입금액: {int(balance_response.tot_buy_amt):,}원
💵 총 평가금액: {int(balance_response.tot_evlt_amt):,}원
📈 총 평가손익: {int(balance_response.tot_evltv_prft):,}원
📊 총 수익률: {balance_response.tot_prft_rt}%
💳 예수금 잔고: {int(balance_response.dbst_bal):,}원
"""

	if balance_response.day_bal_rt:
		content += f"\n📋 보유 종목 ({len(balance_response.day_bal_rt)}개)\n"
		for idx, stock in enumerate(balance_response.day_bal_rt, 1):
			profit_emoji = "🔵" if float(stock.prft_rt) < 0 else "🔴"
			content += f"\n{profit_emoji} [{idx}] {stock.stk_nm} ({stock.stk_cd})"
			content += f"\n   • 현재가: {int(stock.cur_prc):,}원 | 보유: {stock.rmnd_qty}주"
			content += f"\n   • 평가손익: {int(stock.evltv_prft):,}원 | 수익률: {stock.prft_rt}%\n"
	else:
		content += "\n보유 종목이 없습니다."

	return notification_service.send_slack_message(title, content)


def get_order_history(type: str) -> Optional[List[dict]]:
	"""
	주문(체결) 내역을 조회하고 간단한 리스트로 반환합니다.
	파라미터:
	- sell_tp: '1'은 매도, '2'는 매수
	요청에 사용되는 고정값:
	- ord_dt: 호출한 당일 날짜
	- qry_tp: "4"
	- stk_bond_tp: "1"
	- dmst_stex_tp: "%"
	반환: 주문번호(`ord_no`), 종목코드(`stk_cd` 6자리), 체결수량(`cntr_qty` 정수), 체결단가(`cntr_uv` 정수) 리스트
	"""
	token_response = auth_service.get_access_token()
	if not token_response:
		logger.error("토큰을 가져올 수 없습니다.")
		return None

	url = Host + "/api/dostk/acnt"
	headers = {
		"Content-Type": "application/json;charset=UTF-8",
		"Authorization": f"Bearer {token_response.token}",
		"api-id": "kt00007",
	}

	params = {
		"ord_dt": datetime.now().strftime("%Y%m%d"),
		"qry_tp": "4",
		"stk_bond_tp": "1",
		"sell_tp": type,
		"dmst_stex_tp": "%",
	}

	response = requests.post(url, headers=headers, json=params)
	logger.info("주문내역 조회 응답 코드: %s", response.status_code)

	if response.status_code != 200:
		logger.error("주문내역 조회 실패: %s", response.text)
		return None

	data = response.json()
	items = data.get("acnt_ord_cntr_prps_dtl", []) if isinstance(data, dict) else []
	result: List[dict] = []

	for item in items:
		ord_no = item.get("ord_no", "")
		stk_cd_raw = item.get("stk_cd", "")
		# API는 종목코드 앞에 'A'를 붙여서 보내므로 제거하여 6자리로 만듭니다.
		if isinstance(stk_cd_raw, str) and stk_cd_raw.startswith("A"):
			stk_cd = stk_cd_raw[1:]
		else:
			stk_cd = stk_cd_raw

		# 수치 필드 정리
		def _to_int(val: object) -> int:
			try:
				return int(str(val))
			except Exception:
				digits = ''.join(ch for ch in str(val) if ch.isdigit())
				return int(digits) if digits else 0

		cntr_qty = _to_int(item.get("cntr_qty", 0))
		cntr_uv = _to_int(item.get("cntr_uv", 0))

		result.append({
			"ord_no": ord_no,
			"stk_cd": stk_cd,
			"cntr_qty": cntr_qty,
			"cntr_uv": cntr_uv,
		})

	return result
