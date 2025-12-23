from __future__ import annotations

from ..logging_config import get_logger
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Optional
import json
import time

import FinanceDataReader as fdr
import requests

from ..config import INDICES_FILE, get_settings
from . import auth_service

from . import notification_service


logger = get_logger(__name__)


@dataclass(slots=True)
class IndexData:
	date: str
	close: float
	high: float
	high_date: str
	high_diff: float
	high_rate: float
	days_from_high: int

	@classmethod
	def from_dataframe(
		cls, df, date: str, previous_data: Optional[dict] = None
	) -> "IndexData":
		date_obj = datetime.strptime(date, "%Y-%m-%d")
		weekday = date_obj.weekday()
		row_index = 0 if weekday == 0 else 1
		row = df.iloc[row_index]

		current_high = round(float(row["High"]), 2)
		current_close = round(float(row["Close"]), 2)

		if previous_data:
			previous_high = previous_data.get("high", 0)
			previous_high_date = previous_data.get("high_date", date)
			if current_high > previous_high:
				high = current_high
				high_date = date
			else:
				high = previous_high
				high_date = previous_high_date
		else:
			high = current_high
			high_date = date

		high_diff = round(current_close - high, 2)
		high_rate = round((high_diff / high) * 100, 2) if high > 0 else 0.0
		days_from_high = (date_obj - datetime.strptime(high_date, "%Y-%m-%d")).days

		return cls(
			date=date,
			close=current_close,
			high=high,
			high_date=high_date,
			high_diff=high_diff,
			high_rate=high_rate,
			days_from_high=days_from_high,
		)


def _load_previous_indices() -> dict:
	if not INDICES_FILE.exists():
		return {}

	try:
		data = json.loads(INDICES_FILE.read_text(encoding="utf-8"))
		return data.get("indices", {})
	except Exception as exc:
		logger.error("이전 지수 데이터 로드 실패: %s", exc)
		return {}


def _save_indices(all_indices: dict) -> None:
	INDICES_FILE.parent.mkdir(parents=True, exist_ok=True)
	INDICES_FILE.write_text(
		json.dumps({"indices": all_indices}, ensure_ascii=False, indent=2),
		encoding="utf-8",
	)
	logger.info("지수 데이터 저장 완료")


def get_major_indices(date: Optional[str] = None) -> dict:
	previous_indices = _load_previous_indices()
	today = datetime.now()
	search_date = (
		(today - timedelta(days=1)).strftime("%Y-%m-%d")
		if date is None
		else date
	)

	# 나스닥100 지수는 버그가 있어서 제외함.
	indices = {
		"DJI": _read_index("DJI", search_date, previous_indices.get("DJI")),
		"NASDAQ": _read_index("IXIC", search_date, previous_indices.get("NASDAQ")),
		# "NASDAQ100": _read_index("NDX", search_date, previous_indices.get("NASDAQ100")),
		"S&P500": _read_index("S&P500", search_date, previous_indices.get("S&P500")),
	}

	result = {}
	for key, current_data in indices.items():
		if current_data:
			previous_close = previous_indices.get(key, {}).get("close", 0)
			index_dict = asdict(current_data)

			if previous_close > 0:
				change = round(current_data.close - previous_close, 2)
				change_rate = round((change / previous_close) * 100, 2)
				index_dict["change"] = change
				index_dict["change_rate"] = change_rate
			else:
				index_dict["change"] = 0
				index_dict["change_rate"] = 0

			result[key] = index_dict
		else:
			result[key] = None

	try:
		all_indices = _load_previous_indices()
		for key, value in indices.items():
			if value:
				all_indices[key] = asdict(value)
		_save_indices(all_indices)
	except Exception as exc:
		logger.error("지수 데이터 저장 실패: %s", exc)

	return result


def _read_index(symbol: str, date: str, previous_data: Optional[dict]):
	try:
		df = fdr.DataReader(symbol, date, date)
		if df.empty:
			logger.warning("%s 데이터 없음: %s", symbol, date)
			return None
		index_data = IndexData.from_dataframe(df, date, previous_data)
		logger.info("%s (%s): %s", symbol, date, f"{index_data.close:,.2f}")
		return index_data
	except Exception as exc:
		logger.error("%s 조회 오류: %s", symbol, exc)
		return None


def get_korea_indices() -> dict:
	token_response = auth_service.get_access_token()
	if not token_response:
		logger.error("액세스 토큰을 가져올 수 없습니다.")
		return {}

	settings = get_settings()
	url = settings.url_securities_company + "/api/dostk/sect"
	headers = {
		"Content-Type": "application/json;charset=UTF-8",
		"Authorization": f"Bearer {token_response.token}",
		"api-id": "ka20001",
	}

	index_configs = {
		"KOSPI": {"mrkt_tp": "0", "inds_cd": "001"},
		"KOSPI200": {"mrkt_tp": "2", "inds_cd": "201"},
		"KOSDAQ": {"mrkt_tp": "1", "inds_cd": "101"},
	}

	result = {}
	current_date = datetime.now().strftime("%Y-%m-%d")
	previous_indices = _load_previous_indices()

	for index_name, params in index_configs.items():
		try:
			response = requests.post(url, headers=headers, json=params)
			if response.status_code != 200:
				logger.error("%s API 호출 실패: %s", index_name, response.status_code)
				result[index_name] = None
				time.sleep(0.5)
				continue

			data = response.json()
			if data.get("return_code") != 0:
				logger.error("%s 조회 오류: %s", index_name, data.get("return_msg"))
				result[index_name] = None
				time.sleep(0.5)
				continue

			current_price = abs(float(data.get("cur_prc", "0")))
			current_high = abs(float(data.get("high_pric", "0")))
			pred_pre = float(data.get("pred_pre", "0"))
			flu_rt = float(data.get("flu_rt", "0"))

			previous_data = previous_indices.get(index_name)
			if previous_data:
				previous_high = previous_data.get("high", 0)
				previous_high_date = previous_data.get("high_date", current_date)
				if current_high > previous_high:
					high = current_high
					high_date = current_date
				else:
					high = previous_high
					high_date = previous_high_date
			else:
				high = current_high
				high_date = current_date

			high_diff = round(current_price - high, 2)
			high_rate = round((high_diff / high) * 100, 2) if high > 0 else 0.0
			days_from_high = (
				datetime.strptime(current_date, "%Y-%m-%d")
				- datetime.strptime(high_date, "%Y-%m-%d")
			).days

			result[index_name] = {
				"date": current_date,
				"close": current_price,
				"high": high,
				"high_date": high_date,
				"high_diff": high_diff,
				"high_rate": high_rate,
				"days_from_high": days_from_high,
				"change": pred_pre,
				"change_rate": flu_rt,
			}

			logger.info("%s (%s): %s", index_name, current_date, f"{current_price:,.2f}")
			time.sleep(0.5)
		except Exception as exc:
			logger.error("%s 조회 오류: %s", index_name, exc)
			result[index_name] = None
			time.sleep(0.5)

	try:
		all_indices = _load_previous_indices()
		for key, value in result.items():
			if value:
				all_indices[key] = {k: v for k, v in value.items() if k not in {"change", "change_rate"}}
		_save_indices(all_indices)
		logger.info("한국 지수 데이터 저장 완료")
	except Exception as exc:
		logger.error("한국 지수 데이터 저장 실패: %s", exc)

	return result


def send_major_indices_to_slack(date: Optional[str] = None) -> bool:
	indices = get_major_indices(date)
	if not indices or all(v is None for v in indices.values()):
		return notification_service.send_slack_message("❌ 지수 조회 실패", "주요 지수 정보를 가져올 수 없습니다.")

	title = "📈 미국 주요 지수"
	query_date = date if date else datetime.now().strftime("%Y-%m-%d")
	content = f"\n🕐 조회일시: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
	content += f"\n📅 기준일자: {query_date}\n"

	index_names = {
		"DJI": "다우존스",
		"NASDAQ": "나스닥",
		# "NASDAQ100": "나스닥 100",
		"S&P500": "S&P 500",
	}

	for key, data in indices.items():
		if not data:
			continue

		content += f"\n📊 *{index_names.get(key, key)}*"
		content += f"\n• 종가: {data['close']:,.2f}"

		if "change" in data and "change_rate" in data:
			change = data["change"]
			change_rate = data["change_rate"]
			if change != 0:
				change_emoji = "🔴" if change >= 0 else "🔵"
				content += f"\n{change_emoji} 등락: {change:+,.2f} ({change_rate:+.2f}%)"

		if "high" in data and "high_date" in data:
			content += "\n\n⭐ *최고가 정보*"
			content += f"\n• 최고가: {data['high']:,.2f}"
			content += f"\n• 달성일: {data['high_date']}"

			if "days_from_high" in data:
				content += f"\n• 경과일: {data['days_from_high']}일"

			if "high_diff" in data and "high_rate" in data:
				high_diff = data["high_diff"]
				high_rate = data["high_rate"]
				if high_diff < 0:
					content += f"\n🔵 하락: {high_diff:,.2f} ({high_rate:.2f}%)"
				elif high_diff > 0:
					content += f"\n🔴 상승: {high_diff:+,.2f} ({high_rate:+.2f}%)"
				else:
					content += "\n✅ 최고가 달성!"

		content += "\n"

	return notification_service.send_slack_message(title, content)


def send_korea_indices_to_slack() -> bool:
	indices = get_korea_indices()
	if not indices or all(v is None for v in indices.values()):
		return notification_service.send_slack_message("❌ 한국 지수 조회 실패", "한국 주요 지수 정보를 가져올 수 없습니다.")

	title = "📈 한국 주요 지수"
	content = f"\n🕐 조회일시: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
	content += f"\n📅 기준일자: {datetime.now().strftime('%Y-%m-%d')}\n"

	index_names = {
		"KOSPI": "코스피",
		"KOSPI200": "코스피 200",
		"KOSDAQ": "코스닥",
	}

	for key, data in indices.items():
		if not data:
			continue

		content += f"\n📊 *{index_names.get(key, key)}*"
		content += f"\n• 현재가: {data['close']:,.2f}"

		if "change" in data and "change_rate" in data:
			change = data["change"]
			change_rate = data["change_rate"]
			if change != 0:
				change_emoji = "🔴" if change >= 0 else "🔵"
				content += f"\n{change_emoji} 등락: {change:+,.2f} ({change_rate:+.2f}%)"

		if "high" in data and "high_date" in data:
			content += "\n\n⭐ *최고가 정보*"
			content += f"\n• 최고가: {data['high']:,.2f}"
			content += f"\n• 달성일: {data['high_date']}"

			if "days_from_high" in data:
				content += f"\n• 경과일: {data['days_from_high']}일"

			if "high_diff" in data and "high_rate" in data:
				high_diff = data["high_diff"]
				high_rate = data["high_rate"]
				if high_diff < 0:
					content += f"\n🔵 하락: {high_diff:,.2f} ({high_rate:.2f}%)"
				elif high_diff > 0:
					content += f"\n🔴 상승: {high_diff:+,.2f} ({high_rate:+.2f}%)"
				else:
					content += "\n✅ 최고가 달성!"

		content += "\n"

	return notification_service.send_slack_message(title, content)
