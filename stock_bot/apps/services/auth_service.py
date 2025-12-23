from __future__ import annotations

from ..logging_config import get_logger
from dataclasses import dataclass
from datetime import datetime
import json
import requests
from typing import Optional

from ..config import TOKEN_FILE, get_settings
from . import notification_service

logger = get_logger(__name__)

@dataclass(slots=True)
class TokenResponse:
	"""데이터 클래스 형태의 액세스 토큰 응답"""

	expires_dt: str
	token_type: str
	token: str
	return_code: int
	return_msg: str

	@classmethod
	def from_json(cls, json_data: dict) -> "TokenResponse":
		return cls(
			expires_dt=json_data.get("expires_dt", ""),
			token_type=json_data.get("token_type", ""),
			token=json_data.get("token", ""),
			return_code=json_data.get("return_code", -1),
			return_msg=json_data.get("return_msg", ""),
		)


def _notify(title: str, content: str) -> None:
	"""Send Slack notification using `notification_service`.

	Import was previously delayed to avoid circular imports; notification
	module no longer imports auth_service, so we perform a normal call.
	"""

	try:
		notification_service.send_slack_message(title, content)
	except Exception as exc:  # pragma: no cover - best-effort notify
		logger.warning("슬랙 알림 전송 실패: %s", exc)


def get_access_token() -> Optional[TokenResponse]:
	"""저장된 토큰을 재사용하거나, 없다면 새로 발급한다."""

	saved_token = load_token_from_file()
	if saved_token and is_token_valid(saved_token):
		logger.info("저장된 유효한 토큰을 사용합니다.")
		return saved_token

	settings = get_settings()
	url = settings.url_securities_company + "/oauth2/token"
	headers = {"Content-Type": "application/json;charset=UTF-8"}
	params = {
		"grant_type": "client_credentials",
		"appkey": settings.securities_company_appkey,
		"secretkey": settings.securities_company_secretkey,
	}

	response = requests.post(url, headers=headers, json=params)
	logger.info("토큰 발급 응답 코드: %s", response.status_code)

	if response.status_code != 200:
		content = f"오류 발생: {response.text}"
		_notify("⚠️ 액세스 토큰 발급 함수 에러", content)
		logger.error(content)
		return None

	token_response = TokenResponse.from_json(response.json())
	logger.debug("토큰 발급 응답 Body: %s", json.dumps(response.json(), ensure_ascii=False, indent=2))

	if token_response.return_code != 0:
		content = f"오류 발생: {token_response.return_msg}"
		_notify("⚠️ 액세스 토큰 발급 오류", content)
		logger.error(content)
		return None

	save_token_to_file(token_response)
	return token_response


def load_token_from_file() -> Optional[TokenResponse]:
	try:
		TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
		if not TOKEN_FILE.exists():
			TOKEN_FILE.write_text("", encoding="utf-8")
			logger.info("access_token.txt 파일이 생성되었습니다.")
			return None

		content = TOKEN_FILE.read_text(encoding="utf-8").strip()
		if not content:
			return None

		token, expires_dt = content.split(" / ")
		return TokenResponse(
			token=token,
			expires_dt=expires_dt,
			token_type="bearer",
			return_code=0,
			return_msg="저장된 토큰",
		)
	except Exception as exc:
		logger.error("토큰 파일 읽기 오류: %s", exc)
		return None


def is_token_valid(token_response: TokenResponse) -> bool:
	try:
		expire_time = datetime.strptime(token_response.expires_dt, "%Y%m%d%H%M%S")
		return datetime.now() < expire_time
	except Exception as exc:
		logger.error("토큰 유효성 검사 오류: %s", exc)
		return False


def save_token_to_file(token_response: TokenResponse) -> None:
	TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
	TOKEN_FILE.write_text(
		f"{token_response.token} / {token_response.expires_dt}",
		encoding="utf-8",
	)
	logger.info("토큰 정보가 저장되었습니다.")


def revoke_access_token() -> bool:
	saved_token = load_token_from_file()
	if not saved_token or not is_token_valid(saved_token):
		logger.info("저장된 토큰이 없거나 이미 만료되었습니다.")
		TOKEN_FILE.write_text("", encoding="utf-8")
		return False

	settings = get_settings()
	url = settings.url_securities_company + "/oauth2/revoke"
	headers = {"Content-Type": "application/json;charset=UTF-8"}
	params = {
		"appkey": settings.securities_company_appkey,
		"secretkey": settings.securities_company_secretkey,
		"token": saved_token.token,
	}

	response = requests.post(url, headers=headers, json=params)
	logger.info("토큰 폐기 응답 코드: %s", response.status_code)

	if response.status_code == 200:
		title = "🔐 액세스 토큰 폐기 완료"
		content = "\n" + "\n".join(
			[
				"토큰이 성공적으로 폐기되었습니다.",
				f"폐기 시간: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
			]
		)
		_notify(title, content)
	else:
		logger.error("토큰 폐기 API 호출 실패: %s", response.text)
		return False

	TOKEN_FILE.write_text("", encoding="utf-8")
	logger.info("%s 파일 내용이 제거되었습니다.", TOKEN_FILE)
	return True
