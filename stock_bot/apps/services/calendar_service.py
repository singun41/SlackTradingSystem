from __future__ import annotations

from ..logging_config import get_logger
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import List, Optional
import json
import requests

from ..config import HOLIDAYS_FILE, get_settings


logger = get_logger(__name__)


@dataclass(slots=True)
class HolidayItem:
	dateKind: str
	dateName: str
	isHoliday: str
	locdate: int
	seq: int

	@classmethod
	def from_json(cls, json_data: dict) -> "HolidayItem":
		return cls(
			dateKind=json_data.get("dateKind", ""),
			dateName=json_data.get("dateName", ""),
			isHoliday=json_data.get("isHoliday", ""),
			locdate=int(json_data.get("locdate", 0)),
			seq=int(json_data.get("seq", 0)),
		)


@dataclass(slots=True)
class HolidayResponse:
	result_code: str
	result_msg: str
	items: List[HolidayItem]
	total_count: int

	@classmethod
	def from_json(cls, json_data: dict) -> "HolidayResponse":
		response = json_data.get("response", {})
		header = response.get("header", {})
		body = response.get("body", {})
		items_data = body.get("items", {})

		holiday_items: List[HolidayItem] = []
		if items_data and items_data != "":
			item_list = items_data.get("item", [])
			if isinstance(item_list, dict):
				item_list = [item_list]
			holiday_items = [HolidayItem.from_json(item) for item in item_list]

		return cls(
			result_code=header.get("resultCode", ""),
			result_msg=header.get("resultMsg", ""),
			items=holiday_items,
			total_count=int(body.get("totalCount", 0)),
		)


def get_holidays(year: int, month: int) -> Optional[HolidayResponse]:
	settings = get_settings()
	service_key = settings.openapi_key
	if not service_key:
		error_msg = "환경변수 OPENAPI_KEY가 설정되지 않았습니다."
		logger.error(error_msg)
		return None

	params = {
		"serviceKey": service_key,
		"solYear": str(year),
		"solMonth": f"{month:02d}",
		"_type": "json",
		"numOfRows": "20",
	}

	response = requests.get(settings.url_openapi_holiday, params=params)
	logger.info("공휴일 조회 응답 코드: %s", response.status_code)

	if response.status_code != 200:
		logger.error("HTTP 오류: %s - %s", response.status_code, response.text)
		return None

	holiday_response = HolidayResponse.from_json(response.json())
	if holiday_response.result_code == "00":
		logger.info(
			"%s년 %s월 공휴일 조회 성공 (%s개)",
			year,
			month,
			holiday_response.total_count,
		)
		return holiday_response

	logger.error("공휴일 조회 실패: %s", holiday_response.result_msg)
	return None


def save_holidays_to_file(year: int, month: int) -> List[HolidayItem]:
	holiday_response = get_holidays(year, month)
	if not holiday_response:
		logger.error("공휴일 데이터를 가져올 수 없습니다.")
		return []

	HOLIDAYS_FILE.parent.mkdir(parents=True, exist_ok=True)
	holidays_data = [asdict(item) for item in holiday_response.items]
	HOLIDAYS_FILE.write_text(
		json.dumps(holidays_data, ensure_ascii=False, indent=2),
		encoding="utf-8",
	)
	logger.info("공휴일 데이터 저장 (%s개)", len(holidays_data))
	return holiday_response.items


def load_holidays() -> List[HolidayItem]:
	now = datetime.now()
	current_year = now.year
	current_month = now.month

	if not HOLIDAYS_FILE.exists():
		logger.info("holidays.json 파일이 없습니다. 공휴일 데이터를 가져옵니다.")
		return save_holidays_to_file(current_year, current_month)

	try:
		holidays_data = json.loads(HOLIDAYS_FILE.read_text(encoding="utf-8"))
		holiday_items = [HolidayItem(**item) for item in holidays_data]

		current_month_start = int(f"{current_year}{current_month:02d}01")
		current_month_end = int(f"{current_year}{current_month:02d}31")

		has_current_month_data = any(
			current_month_start <= item.locdate <= current_month_end
			for item in holiday_items
		)

		if not has_current_month_data:
			logger.info(
				"%s년 %s월 공휴일 데이터가 없습니다. 새로 가져옵니다.",
				current_year,
				current_month,
			)
			return save_holidays_to_file(current_year, current_month)

		logger.info("공휴일 데이터 로드 완료 (%s개)", len(holiday_items))
		return holiday_items
	except Exception as exc:
		logger.error("공휴일 데이터 로드 오류: %s", exc)
		return []


def is_holiday_today() -> bool:
	today = int(datetime.now().strftime("%Y%m%d"))
	holidays = load_holidays()

	for holiday in holidays:
		if holiday.locdate == today and holiday.isHoliday == "Y":
			logger.info("오늘은 공휴일입니다: %s", holiday.dateName)
			return True

	logger.info("오늘은 공휴일이 아닙니다.")
	return False
