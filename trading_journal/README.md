Trading Journal
===============

Django 기반의 매매일지 웹 애플리케이션입니다.<br>
stock_bot이 기록한 매매 데이터를 조회·분석하고, 필요 시 관리자 화면에서 직접 수정할 수 있습니다.

## 기술 스택

- Python 3.13.2
- Django 6.0
- MariaDB / MySQL (InnoDB, UTF8MB4)
- mysqlclient 2.2.7
- ASGI 준비(asgiref 3.11.0)

## 시스템 내 역할

- 자동매매/슬랙 명령으로 생성된 매매 내역을 **사람이 보기 편한 웹 매매일지**로 제공
- 계좌·종목별 현황, 매수/매도 내역, 손익 등을 한눈에 확인
- Django Admin을 통해 데이터 정정, 메모 추가 등 수동 관리 기능 제공

## 주요 기능

- 계좌/종목별 대시보드 (데스크톱/모바일 화면 제공)
- 종목별 매매 이력 조회 및 페이징
- 차트용 JSON API 제공 (예: /api/chart-data/)
- 관리자 페이지에서 매매 내역 수정 및 추가 입력

## 빠른 시작

1. 가상환경 및 의존성 설치
   ```bash
   cd trading_journal
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. DB 및 환경 변수 설정
   - stock_bot과 동일한 DB를 바라보도록 DB_NAME/DB_USERNAME/DB_PASSWORD 등을 설정
   - 필요한 경우 .env 파일을 만들어 사용

3. 마이그레이션 및 슈퍼유저 생성
   ```bash
   python manage.py migrate
   python manage.py createsuperuser  # 또는 init_superuser 커맨드 사용
   ```

4. 개발 서버 실행
   ```bash
   python manage.py runserver
   ```

## 환경 변수

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `DB_NAME` | `stock` | 사용 DB 스키마 이름 |
| `DB_USERNAME` | `root` | DB 계정 |
| `DB_PASSWORD` | `root` | DB 비밀번호 |
| `DB_HOST` | `127.0.0.1` | DB 호스트 |
| `DB_PORT` | `3306` | DB 포트 |
| `TZ` | `UTC` | Django 타임존 |
| `LOG_LEVEL` | `DEBUG` (개발) | 앱/장고 로그 레벨 |
| `LOG_BACKUP_COUNT` | `30` | 로그 로테이션 보관 개수 |
| `DJANGO_SUPERUSER_USERNAME` | `admin` | 초기 슈퍼유저 아이디 |
| `DJANGO_SUPERUSER_PASSWORD` | `admin` | 초기 슈퍼유저 비밀번호 |
| `DJANGO_SUPERUSER_EMAIL` | `` | 선택 |

필요 시 `.env` 파일을 만들어 로컬에서 export 하거나 `python-dotenv`와 함께 사용할 수 있습니다.

## 관련 프로젝트

- stock_bot: 매매 실행 및 매매일지 데이터를 기록하는 FastAPI 백엔드
- slack_bot_api: 슬랙 명령을 통해 stock_bot을 제어하는 FastAPI 서버

