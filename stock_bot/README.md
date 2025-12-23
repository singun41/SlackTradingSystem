Stock Bot
=========

FastAPI 기반으로 구현된 주식 자동매매·조회 백엔드 서비스입니다.<br>
슬랙 봇(slack_bot_api)과 연동되어 실제 주문, 잔고·지수 조회, 매매일지 자동 기록을 담당합니다.

## 기술 스택

- Python 3.13.2
- FastAPI 0.124.0
- SQLModel + MariaDB/MySQL (mysql+pymysql 드라이버)
- FinanceDataReader 0.9.96 (지수 조회)
- requests (증권사 REST API 호출)
- pydantic-settings (.env 기반 설정 관리)

## 시스템 내 역할

- 슬랙에서 들어온 명령(잔고, 지수, 종목 관리, 자동매수 등)을 처리하는 **핵심 트레이딩 엔진**
- 증권사 REST API와 통신하여 주문, 체결, 잔고, 지수 정보를 가져와 가공
- 매매 결과를 DB에 기록하여, Django 기반 trading_journal에서 매매일지를 조회·수정할 수 있도록 데이터 제공

## 주요 기능

- 자동 매수 스케줄러
  - 요일/수량/종목을 미리 설정해 두면, 지정된 스케줄에 따라 자동 매수
  - 주문 후 실제 체결 내역을 다시 조회하여 매매일지에 기록
- 잔고·지수 조회
  - 보유 종목, 평가손익, 수익률 등 잔고 정보를 조회
  - 국내/해외 주요 지수 조회 및 슬랙 알림 전송
- 매매일지 관리 API
  - 종목(Stock)과 매매 이력(Trade) 등록/조회
  - 자동 매매 결과를 기반으로 매매일지 자동 생성
- 주문 대상 종목 JSON 관리
  - data/order_stocks.json을 조회/추가/수정/삭제하는 API 제공

## 빠른 시작

1. 가상환경 생성 및 의존성 설치
   ```bash
   cd stock_bot
   python3 -m venv .venv
   source .venv/bin/activate  # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. 환경 변수(.env) 설정
  - 증권사 API 정보: URL_SECURITIES_COMPANY, URL_OPENAPI_HOLIDAY, OPENAPI_KEY, SECURITIES_COMPANY_APPKEY, SECURITIES_COMPANY_SECRETKEY 등
  - DB 접속 정보: DATABASE_URL(전체 URL) 또는 DB_DRIVER/DB_USERNAME/DB_PASSWORD/DB_HOST/DB_PORT/DB_NAME 조합
  - (선택) 슬랙 알림용 SLACK_WEBHOOK_URL_STOCK

3. 개발 서버 실행
   ```bash
   uvicorn apps.main:app --reload
   ```
  - Swagger 문서: http://localhost:8000/docs
  - Health 체크: http://localhost:8000/health

## 환경 변수 예시

```env
# 증권사/OpenAPI 관련
URL_SECURITIES_COMPANY=...
URL_OPENAPI_HOLIDAY=...
OPENAPI_KEY=...
SECURITIES_COMPANY_APPKEY=...
SECURITIES_COMPANY_SECRETKEY=...

# Slack Webhook (선택)
SLACK_WEBHOOK_URL_STOCK=...

# DB 접속 설정 (둘 중 하나 선택)

# 1. 완성된 DATABASE_URL 직접 사용
DATABASE_URL="mysql+pymysql://user:password@host:3306/dbname"

# 2. 개별 항목으로 구성 (설정 시 DATABASE_URL 대신 사용됨)
DB_DRIVER=mysql+pymysql
DB_USERNAME=your_user
DB_PASSWORD=your_password
DB_HOST=localhost
DB_PORT=3306
DB_NAME=stock
```

apps.config.Settings 가 위 값을 읽어 실제로 사용하는 DB URL을 조립합니다.

## 관련 프로젝트

- slack_bot_api: 슬랙 명령을 받아 이 stock_bot API를 호출하는 FastAPI 서버
- trading_journal: stock_bot이 기록한 매매 데이터를 웹 매매일지로 보여주는 Django 앱
