from __future__ import annotations

from ..logging_config import get_logger
from dataclasses import dataclass
from typing import Literal, Optional, List
import json
import requests

from ..config import get_settings, ORDER_STOCK_FILE
from . import auth_service, notification_service, scan_service

Host = get_settings().url_securities_company
ExchangeType = Literal["KRX", "NXT", "SOR"]


logger = get_logger(__name__)


@dataclass(slots=True)
class OrderResponse:
	ord_no: str
	return_code: int
	return_msg: str

	@classmethod
	def from_json(cls, json_data: dict) -> "OrderResponse":
		return cls(
			ord_no=json_data.get("ord_no", ""),
			return_code=json_data.get("return_code", -1),
			return_msg=json_data.get("return_msg", ""),
		)


def calculate_additional_quantity_by_profit(stock_code: str) -> int:
	found_stock = scan_service.get_stock_balance_by_code(stock_code)
	if not found_stock:
		logger.info("종목코드 %s는 보유 종목에 없습니다. 추가 수량 0", stock_code)
		return 0

	try:
		profit_rate = float(found_stock.prft_rt)
	except ValueError:
		title = "⚠️ 추가 매수 수량 계산 오류"
		content = f"종목코드: {stock_code}\n수익률 변환 오류: {found_stock.prft_rt}"
		notification_service.send_slack_message(title, content)
		logger.error(content)
		return 0

	if profit_rate > -10:
		additional_qty = 0
	elif profit_rate > -20:
		additional_qty = 1
	elif profit_rate > -30:
		additional_qty = 2
	elif profit_rate > -40:
		additional_qty = 3
	elif profit_rate > -50:
		additional_qty = 4
	else:
		additional_qty = 5

	logger.info(
		"%s (%s) 수익률: %s%% -> 추가 수량: %s주",
		found_stock.stk_nm,
		stock_code,
		profit_rate,
		additional_qty,
	)
	return additional_qty


def buy_stock(
	exchange_type: ExchangeType,
	stock_code: str,
	stock_name: str,
	quantity: int,
	add_by_profit: bool = False,
	send_notification: bool = True,
) -> Optional[dict]:
	result = {
		"success": False,
		"stock_name": stock_name,
		"stock_code": stock_code,
		"exchange_type": exchange_type,
		"quantity": quantity,
		"order_no": "",
		"message": "",
	}

	if exchange_type not in ["KRX", "NXT", "SOR"]:
		error_msg = (
			f"오류: 거래소 구분 코드는 KRX, NXT, SOR 중 하나여야 합니다. 입력값: {exchange_type}"
		)
		result["message"] = error_msg
		if send_notification:
			title = "❌ 매수 주문 실패"
			content = f"{error_msg}\n종목코드: {stock_code} 종목명: {stock_name}"
			notification_service.send_slack_message(title, content)
		logger.error(error_msg)
		return result

	total_quantity = quantity
	if add_by_profit:
		additional_qty = calculate_additional_quantity_by_profit(stock_code)
		total_quantity = quantity + additional_qty
		logger.info(
			"기본 수량: %s주 + 추가 수량: %s주 = 총 주문 수량: %s주",
			quantity,
			additional_qty,
			total_quantity,
		)

	token_response = auth_service.get_access_token()
	if not token_response:
		error_msg = "토큰을 가져올 수 없습니다."
		result["message"] = error_msg
		result["quantity"] = total_quantity
		logger.error(error_msg)
		return result

	url = Host + "/api/dostk/ordr"
	headers = {
		"Content-Type": "application/json;charset=UTF-8",
		"Authorization": f"Bearer {token_response.token}",
		"api-id": "kt10000",
	}

	params = {
		"dmst_stex_tp": exchange_type,
		"stk_cd": stock_code,
		"trde_tp": "3",
		"ord_qty": str(total_quantity),
	}

	response = requests.post(url, headers=headers, json=params)
	logger.info("매수 주문 응답 코드: %s", response.status_code)
	result["quantity"] = total_quantity

	if response.status_code == 200:
		order_response = OrderResponse.from_json(response.json())
		logger.info("=== 매수 주문 결과 ===")
		logger.info("주문번호: %s", order_response.ord_no)
		logger.info("거래소: %s", exchange_type)
		logger.info("종목코드: %s", stock_code)
		logger.info("종목명: %s", stock_name)
		logger.info("주문수량: %s주", f"{total_quantity:,}")
		logger.info("응답 메시지: %s", order_response.return_msg)

		result["success"] = True
		result["order_no"] = order_response.ord_no
		result["message"] = order_response.return_msg

		if send_notification:
			title = "📝 매수 주문 완료"
			content = f"""
주문번호: {order_response.ord_no}
거래소: {exchange_type}
종목코드: {stock_code}
종목명: {stock_name}
주문수량: {total_quantity:,}주
응답: {order_response.return_msg}
"""
			notification_service.send_slack_message(title, content)
	else:
		error_msg = response.text
		result["message"] = error_msg
		if send_notification:
			notification_service.send_slack_message("❌ 매수 주문 실패", error_msg)
		logger.error("매수 주문 실패: %s", error_msg)

	return result


def send_order_stocks_to_slack(
	group: Optional[str] = None,
	alias: Optional[str] = None,
) -> bool:
	"""Send order_stocks.json entries to Slack.

	Parameters:
	- group: optional group filter (matches `group` exactly)
	- alias: optional alias filter (matches `alias` exactly)
	- webhook_url: optional Slack Incoming Webhook URL. If not provided,
		`get_settings().slack_webhook_url_stock` will be used.

	Returns True on success, False otherwise.
	"""

	# Load order_stocks.json
	try:
		with open(ORDER_STOCK_FILE, "r", encoding="utf-8") as f:
			data = json.load(f)
		stocks = data.get("stocks", [])
	except Exception as e:
		logger.exception("order_stocks.json을 읽는 중 오류 발생: %s", e)
		return False

	# Filter stocks
	def matches(s: dict) -> bool:
		if group and s.get("group") != group:
			return False
		if alias and s.get("alias") != alias:
			return False
		return True

	filtered = [s for s in stocks if matches(s)]
	title = "📝 등록된 종목 리스트"

	if not filtered:
		content = f"조건(group={group}, alias={alias})에 해당하는 종목이 없습니다."
		return notification_service.send_slack_message(title, content)
	
	# Build message text
	lines = [f"*종목 리스트* (group={group or 'ALL'}, alias={alias or 'ALL'})"]
	for s in filtered:
		line = (
			f"• {s.get('alias','')} — {s.get('stock_name','')} ({s.get('stock_code','')}) "
			f"[{s.get('market','')}] 주문: {s.get('order')} 수량: {s.get('order_quantity')}"
		)
		if s.get("order_days"):
			line += f" 요일: {', '.join(s.get('order_days'))}"
		lines.append(line)

	message = "\n".join(lines)

	# Send to Slack via notification_service
	content = message
	return notification_service.send_slack_message(title, content)


# Normalize order_days if provided
def _convert_days(days: Optional[List[str]]) -> List[str]:
	if not days:
		return []
	kor_map = {
		"월": "mon",
		"월요일": "mon",
		"화": "tue",
		"화요일": "tue",
		"수": "wed",
		"수요일": "wed",
		"목": "thu",
		"목요일": "thu",
		"금": "fri",
		"금요일": "fri",
		"토": "sat",
		"토요일": "sat",
		"일": "sun",
		"일요일": "sun",
	}
	eng_map = {
		"mon": "mon",
		"monday": "mon",
		"tue": "tue",
		"tuesday": "tue",
		"wed": "wed",
		"wednesday": "wed",
		"thu": "thu",
		"thursday": "thu",
		"fri": "fri",
		"friday": "fri",
		"sat": "sat",
		"saturday": "sat",
		"sun": "sun",
		"sunday": "sun",
	}
	converted: List[str] = []
	for d in days:
		if not isinstance(d, str):
			continue
		raw = d.strip()
		if raw in kor_map:
			val = kor_map[raw]
			if val not in converted:
				converted.append(val)
			continue
		low = raw.lower()
		if low in eng_map:
			val = eng_map[low]
			if val not in converted:
				converted.append(val)
			continue
		logger.warning("알 수 없는 order_days 항목: %s", d)
	return converted


def add_order_stock(
	stock_name: str,
	alias: str,
	group: str,
	order: bool,
	market: str,
	stock_code: str,
	order_quantity: int,
	add_by_profit: bool,
	order_days: List[str],
) -> bool:
	"""Add a new stock entry into `order_stocks.json`.

	All parameters are required. If `stock_code` already exists in the
	file, send an error message to Slack and return False.
	Returns True on successful addition.
	"""

	title_error = "❌ 종목 등록 실패"
	title_success = "✅ 종목 등록 완료"

	# Load existing file (or initialize structure)
	try:
		if not ORDER_STOCK_FILE.exists():
			data = {"account_name": "기본 계좌", "stocks": []}
		else:
			with ORDER_STOCK_FILE.open("r", encoding="utf-8") as f:
				data = json.load(f)
		stocks = data.get("stocks", [])
	except Exception as exc:
		logger.exception("order_stocks.json 읽기/파싱 중 오류: %s", exc)
		notification_service.send_slack_message(title_error, f"파일을 읽는 중 오류가 발생했습니다: {exc}")
		return False

	# Duplicate check by stock_code
	for s in stocks:
		if s.get("stock_code") == stock_code:
			content = f"종목코드 `{stock_code}` 가 이미 등록되어 있습니다. 등록을 취소합니다."
			notification_service.send_slack_message(title_error, content)
			logger.info("중복 등록 시도: %s", stock_code)
			return False
		
		if s.get("alias") == alias:
			content = f"별칭 `{alias}` 가 이미 등록되어 있습니다. 등록을 취소합니다."
			notification_service.send_slack_message(title_error, content)
			logger.info("중복 등록 시도: %s", alias)
			return False

	order_days = _convert_days(order_days)

	# Build new entry
	new_entry = {
		"stock_name": stock_name,
		"alias": alias,
		"group": group,
		"order": bool(order),
		"market": market,
		"stock_code": stock_code,
		"order_quantity": int(order_quantity),
		"add_by_profit": bool(add_by_profit),
		"order_days": order_days or [],
	}

	stocks.append(new_entry)
	data["stocks"] = stocks

	# Save file
	try:
		ORDER_STOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
		with ORDER_STOCK_FILE.open("w", encoding="utf-8") as f:
			json.dump(data, f, ensure_ascii=False, indent=2)
	except Exception as exc:
		logger.exception("order_stocks.json 저장 중 오류: %s", exc)
		notification_service.send_slack_message(title_error, f"파일 저장 중 오류가 발생했습니다: {exc}")
		return False

	# Notify success
	content = (
		f"새 종목이 등록되었습니다.\n• 이름: {stock_name} ({alias})\n• 코드: {stock_code}\n"
		f"• 시장: {market} | 주문: {order} | 수량: {order_quantity}\n• 그룹: {group}"
	)
	if order_days:
		content += f"\n• 주문 요일: {', '.join(order_days)}"

	notification_service.send_slack_message(title_success, content)
	logger.info("종목 등록 완료: %s (%s)", stock_name, stock_code)
	return True


def update_order_stock(
	alias: str,
	order: bool,
	order_quantity: int,
	group: Optional[str] = None,
	market: Optional[str] = None,
	stock_name: Optional[str] = None,
	stock_code: Optional[str] = None,
	add_by_profit: Optional[bool] = None,
	order_days: Optional[List[str]] = None,
) -> bool:
	"""Update the first stock entry matching `alias` in `order_stocks.json`.

	Required parameters:
	- alias, order, order_quantity

	Optional parameters: group, market, stock_name, stock_code, add_by_profit, order_days

	If an optional parameter is None it will not overwrite the existing value.
	Returns True on success, False otherwise.
	"""

	title_error = "❌ 종목 수정 실패"
	title_success = "✅ 종목 수정 완료"

	# Load file
	try:
		with ORDER_STOCK_FILE.open("r", encoding="utf-8") as f:
			data = json.load(f)
		stocks = data.get("stocks", [])
	except Exception as exc:
		logger.exception("order_stocks.json 읽기/파싱 중 오류: %s", exc)
		notification_service.send_slack_message(title_error, f"파일을 읽는 중 오류가 발생했습니다: {exc}")
		return False

	# Find first matching alias
	target = None
	for s in stocks:
		if s.get("alias") == alias:
			target = s
			break

	if not target:
		content = f"alias `{alias}` 에 해당하는 종목을 찾을 수 없습니다. 수정 취소합니다."
		notification_service.send_slack_message(title_error, content)
		logger.info("수정 실패 - alias 미발견: %s", alias)
		return False

	# If stock_code is being changed, ensure no duplicate
	if stock_code and stock_code != target.get("stock_code"):
		for s in stocks:
			if s.get("stock_code") == stock_code:
				content = f"종목코드 `{stock_code}` 가 이미 다른 항목에 등록되어 있습니다. 수정을 취소합니다."
				notification_service.send_slack_message(title_error, content)
				logger.info("수정 실패 - 중복 종목코드: %s", stock_code)
				return False
			
			if s.get("alias") == alias:
				content = f"별칭 `{alias}` 가 이미 다른 항목에 등록되어 있습니다. 수정을 취소합니다."
				notification_service.send_slack_message(title_error, content)
				logger.info("수정 실패 - 중복 별칭: %s", alias)
				return False

	# Apply updates (preserve fields when optional params are None)
	target["order"] = bool(order)
	target["order_quantity"] = int(order_quantity)
	if group is not None:
		target["group"] = group
	if market is not None:
		target["market"] = market
	if stock_name is not None:
		target["stock_name"] = stock_name
	if stock_code is not None:
		target["stock_code"] = stock_code
	if add_by_profit is not None:
		target["add_by_profit"] = bool(add_by_profit)
	if order_days is not None:
		target["order_days"] = _convert_days(order_days)

	# Save file
	try:
		ORDER_STOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
		with ORDER_STOCK_FILE.open("w", encoding="utf-8") as f:
			json.dump(data, f, ensure_ascii=False, indent=2)
	except Exception as exc:
		logger.exception("order_stocks.json 저장 중 오류: %s", exc)
		notification_service.send_slack_message(title_error, f"파일 저장 중 오류가 발생했습니다: {exc}")
		return False

	# Notify success
	content = (
		f"종목이 수정되었습니다.\n"
		f"• 이름: {target.get('stock_name')} ({target.get('alias')})\n"
		f"• 코드: {target.get('stock_code')}\n"
		f"• 시장: {target.get('market')} | 주문: {target.get('order')} | 수량: {target.get('order_quantity')}\n"
		f"• 그룹: {target.get('group')}"
	)
	if target.get("order_days"):
		content += f"\n• 주문 요일: {', '.join(target.get('order_days'))}"

	notification_service.send_slack_message(title_success, content)
	logger.info("종목 수정 완료: %s (%s)", target.get("stock_name"), target.get("stock_code"))
	return True


def remove_order_stock(alias: str) -> bool:
	"""Remove the stock entry matching `alias` from `order_stocks.json`.

	Returns True on success, False on failure.
	"""

	title_error = "❌ 종목 삭제 실패"
	title_success = "✅ 종목 삭제 완료"

	# Load file
	try:
		with ORDER_STOCK_FILE.open("r", encoding="utf-8") as f:
			data = json.load(f)
		stocks = data.get("stocks", [])
	except Exception as exc:
		logger.exception("order_stocks.json 읽기/파싱 중 오류: %s", exc)
		notification_service.send_slack_message(title_error, f"파일을 읽는 중 오류가 발생했습니다: {exc}")
		return False

	# Find by alias
	removed = None
	for i, s in enumerate(stocks):
		if s.get("alias") == alias:
			removed = stocks.pop(i)
			break

	if not removed:
		content = f"alias `{alias}` 에 해당하는 종목을 찾을 수 없습니다. 삭제를 취소합니다."
		notification_service.send_slack_message(title_error, content)
		logger.info("삭제 실패 - alias 미발견: %s", alias)
		return False

	data["stocks"] = stocks

	# Save file
	try:
		ORDER_STOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
		with ORDER_STOCK_FILE.open("w", encoding="utf-8") as f:
			json.dump(data, f, ensure_ascii=False, indent=2)
	except Exception as exc:
		logger.exception("order_stocks.json 저장 중 오류: %s", exc)
		notification_service.send_slack_message(title_error, f"파일 저장 중 오류가 발생했습니다: {exc}")
		return False

	# Notify success
	content = (
		f"종목이 삭제되었습니다.\n"
		f"• 이름: {removed.get('stock_name')} ({removed.get('alias')})\n"
		f"• 코드: {removed.get('stock_code')}\n"
		f"• 그룹: {removed.get('group')}"
	)
	notification_service.send_slack_message(title_success, content)
	logger.info("종목 삭제 완료: %s (%s)", removed.get("stock_name"), removed.get("stock_code"))
	return True


def update_order_stock_alias(stock_code: str, alias: str) -> bool:
	"""Update the alias for the stock with the given `stock_code`.

	Ensures the new alias is not already used by another entry.
	Returns True on success, False on failure.
	"""

	title_error = "❌ 별칭 수정 실패"
	title_success = "✅ 별칭 수정 완료"

	# Load file
	try:
		with ORDER_STOCK_FILE.open("r", encoding="utf-8") as f:
			data = json.load(f)
		stocks = data.get("stocks", [])
	except Exception as exc:
		logger.exception("order_stocks.json 읽기/파싱 중 오류: %s", exc)
		notification_service.send_slack_message(title_error, f"파일을 읽는 중 오류가 발생했습니다: {exc}")
		return False

	# Check alias uniqueness
	for s in stocks:
		if s.get("alias") == alias:
			content = f"별칭 `{alias}` 가 이미 등록되어 있습니다. 수정 취소합니다."
			notification_service.send_slack_message(title_error, content)
			logger.info("별칭 중복 시도: %s", alias)
			return False

	# Find by stock_code
	target = None
	for s in stocks:
		if s.get("stock_code") == stock_code:
			target = s
			break

	if not target:
		content = f"종목코드 `{stock_code}` 에 해당하는 종목을 찾을 수 없습니다. 수정 취소합니다."
		notification_service.send_slack_message(title_error, content)
		logger.info("별칭 수정 실패 - 종목코드 미발견: %s", stock_code)
		return False

	old_alias = target.get("alias")
	target["alias"] = alias

	# Save file
	try:
		ORDER_STOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
		with ORDER_STOCK_FILE.open("w", encoding="utf-8") as f:
			json.dump(data, f, ensure_ascii=False, indent=2)
	except Exception as exc:
		logger.exception("order_stocks.json 저장 중 오류: %s", exc)
		notification_service.send_slack_message(title_error, f"파일 저장 중 오류가 발생했습니다: {exc}")
		return False

	# Notify success
	content = (
		f"종목 별칭이 수정되었습니다.\n"
		f"• 이름: {target.get('stock_name')} ({old_alias} -> {alias})\n"
		f"• 코드: {target.get('stock_code')}\n"
		f"• 그룹: {target.get('group')}"
	)
	notification_service.send_slack_message(title_success, content)
	logger.info("별칭 수정 완료: %s -> %s (%s)", old_alias, alias, stock_code)
	return True
