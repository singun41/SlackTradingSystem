"""공통 로깅 설정 모듈.

환경변수
- `LOG_DIR`: 로그 파일을 저장할 디렉터리 (예: `/log`).
- `LOG_FILE`: 직접 로그 파일 경로를 지정할 수도 있음 (우선순위 있음).

파일 로깅이 지정되지 않으면 콘솔(stdout)로만 로깅합니다.
"""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Optional


def _get_log_file_from_env() -> Optional[str]:
	"""환경변수에서 로그 파일 경로를 결정.

	우선순위: LOG_FILE > (LOG_DIR + '/app.log')
	"""
	log_file = os.environ.get("LOG_FILE")
	if log_file:
		return log_file
	log_dir = os.environ.get("LOG_DIR")
	if log_dir:
		return str(Path(log_dir) / "app.log")
	return None


def setup_logging(level: int = logging.INFO) -> None:
	"""애플리케이션 전역 로깅 설정.

	Args:
		level: 로그 레벨 (기본값: INFO)
	"""
	# 루트 로거 설정
	root_logger = logging.getLogger()
	root_logger.setLevel(level)

	# 기존 핸들러 제거 (중복 방지)
	for handler in root_logger.handlers[:]:
		root_logger.removeHandler(handler)

	# 포맷터 설정 - 타임스탬프, 로그레벨, 모듈명, 메시지
	formatter = logging.Formatter(
		fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
		datefmt="%Y-%m-%d %H:%M:%S",
	)

	# 콘솔 핸들러 생성
	console_handler = logging.StreamHandler(sys.stdout)
	console_handler.setLevel(level)
	console_handler.setFormatter(formatter)
	root_logger.addHandler(console_handler)

	# 파일 핸들러가 필요한지 확인
	log_file = _get_log_file_from_env()
	if log_file:
		try:
			log_path = Path(log_file)
			log_path.parent.mkdir(parents=True, exist_ok=True)
			# 날짜별 회전: 매일 자정에 회전
			# backupCount는 보관할 파일 개수 (일 단위) - 기본 30일로 설정
			backup_count = int(os.environ.get("LOG_BACKUP_COUNT", "30"))
			file_handler = TimedRotatingFileHandler(
				filename=str(log_path), when="midnight", interval=1, backupCount=backup_count, encoding="utf-8",
			)
			# 파일명 뒤에 날짜가 붙도록 suffix 조정 (예: app.log.2025-12-11)
			file_handler.suffix = "%Y-%m-%d"
			file_handler.setLevel(level)
			file_handler.setFormatter(formatter)
			root_logger.addHandler(file_handler)
		except Exception:
			# 파일 핸들러 생성 실패 시 콘솔에 경고 출력
			root_logger.warning("Failed to create log file handler for %s", log_file)

	# uvicorn 로거도 같은 포맷 사용 (콘솔 + 파일 모두 적용됨)
	for logger_name in ["uvicorn", "uvicorn.access", "uvicorn.error"]:
		logger = logging.getLogger(logger_name)
		logger.handlers.clear()
		# uvicorn 로그가 루트의 핸들러들과 함께 출력되도록 propagate True로 유지하거나
		# 여기서는 루트와 동일한 핸들러들을 추가해 명시적으로 설정
		for h in root_logger.handlers:
			logger.addHandler(h)
		logger.propagate = False


def get_logger(name: str) -> logging.Logger:
	"""모듈별 로거 반환.

	Args:
		name: 로거 이름 (보통 __name__ 사용)

	Returns:
		설정된 로거 인스턴스
	"""
	return logging.getLogger(name)
