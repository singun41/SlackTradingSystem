from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
TOKEN_FILE = DATA_DIR / "access_token.txt"
INDICES_FILE = DATA_DIR / "indices.json"
HOLIDAYS_FILE = DATA_DIR / "holidays.json"
ORDER_STOCK_FILE = DATA_DIR / "order_stocks.json"


class Settings(BaseSettings):
	"""환경 변수 및 .env 파일에서 애플리케이션 설정을 로드."""

	url_securities_company: str
	url_openapi_holiday: str
	slack_webhook_url_stock: str | None = None
	openapi_key: str | None = None
	securities_company_appkey: str | None = None
	securities_company_secretkey: str | None = None
	database_url: str | None = None

	# 개별 DB 구성 항목 (환경변수로 주입 가능)
	db_driver: str = "mysql+pymysql"
	db_username: str | None = None
	db_password: str | None = None
	db_host: str | None = None
	db_port: int | None = None
	db_name: str | None = None

	@property
	def resolved_database_url(self) -> str:
		# 1) 명시적 DATABASE_URL이 있으면 우선 사용
		if self.database_url:
			return self.database_url
		# 2) 개별 항목들이 모두 있으면 URL.create로 조립
		if self.db_username and self.db_password and self.db_host and self.db_name:
			url = URL.create(
				drivername=self.db_driver,
				username=self.db_username,
				password=self.db_password,
				host=self.db_host,
				port=self.db_port or 3306,
				database=self.db_name,
			)

			# render_as_string(hide_password=False)로 실제 패스워드 포함된 URL 생성
			# str(url_obj)는 패스워드를 마스킹한 문자열로 반환해서 DB 연결에 사용할 수 없음.
			return url.render_as_string(hide_password=False)
		
		# 3) 둘 다 없으면 기본값(안정적 실패 또는 디폴트) 반환
		raise RuntimeError("No database configuration found (DATABASE_URL or DB_* env vars)")

	model_config = SettingsConfigDict(
		env_file=".env",
		env_file_encoding="utf-8",
		case_sensitive=False,
		extra="ignore",
	)

	@property
	def has_slack_webhook(self) -> bool:
		return bool(self.slack_webhook_url_stock)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
	"""Load environment-backed settings exactly once."""

	return Settings()  # type: ignore[call-arg]
