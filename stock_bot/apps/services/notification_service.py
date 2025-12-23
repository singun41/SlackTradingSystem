from __future__ import annotations

from ..logging_config import get_logger
import json
import requests

from ..config import get_settings


logger = get_logger(__name__)

def send_slack_message(title: str, content: str) -> bool:
	settings = get_settings()
	webhook_url = settings.slack_webhook_url_stock

	if not webhook_url:
		logger.warning("환경변수 SLACK_WEBHOOK_URL_STOCK이 설정되지 않았습니다.")
		return False

	payload = {"text": f"*{title}*\n{content}"}
	response = requests.post(
		webhook_url,
		data=json.dumps(payload),
		headers={"Content-Type": "application/json"},
	)

	if response.status_code == 200:
		logger.info("슬랙 메시지 전송 성공: %s", title)
		return True

	logger.error(
		"슬랙 메시지 전송 실패: %s - %s", response.status_code, response.text
	)
	return False
