
Slack Bot API
=============

슬랙과 stock_bot 사이를 이어 주는 FastAPI 기반 백엔드입니다.<br>
슬랙에서 봇을 멘션하거나 명령을 입력하면, 적절한 stock_bot API를 호출해 트레이딩 로직을 실행합니다.

## 기술 스택

- Python 3.13.2
- FastAPI 0.124.0
- slack-bolt 1.27.0
- uvicorn

## 시스템 내 역할

- 슬랙의 키워드/명령을 해석하고, 사용자가 이해하기 쉬운 대화 흐름으로 안내
- 잔고 조회, 지수 조회, 자동매수 설정, 종목 추가·수정·삭제 등 명령을 stock_bot REST API로 전달
- 트레이딩 결과나 조회 결과를 슬랙 메시지로 포맷해 슬랙 채널에 응답

## 주요 특징

- FastAPI + slack-bolt 기반 슬랙 앱 백엔드
- 채널/사용자별 인메모리 상태 관리로 단계형(다단계) 명령 지원 (TTL 기본 5분)
- 한 줄 슬래시 형식(`종목추가/...`)과 대화형 흐름(`@bot 종목 → 추가 → ...`)을 모두 지원

## 설치 및 실행

1. 가상환경 생성 및 의존성 설치
   ```bash
   cd slack_bot_api
   python3.13 -m venv .venv
   source .venv/bin/activate
   pip install -U pip
   pip install -r requirements.txt
   ```

2. 환경 변수(.env) 설정

	필수 환경 변수:
	- `SLACK_BOT_TOKEN` — 봇 사용자 OAuth 토큰
	- `SLACK_SIGNING_SECRET` — 슬랙 서명 시크릿
	- `CHANNEL_ID_STOCK` — 스톡 관련 명령을 들을 채널 ID
	- `URL_STOCKBOT` — 내부/외부 stock_bot 서비스의 기본 URL (예: https://internal.stockbot.local)

	선택 환경 변수:
	- `URL_TRADING_JOURNAL` — 매매일지 주소 출력용
	- `LOG_DIR` 또는 `LOG_FILE` — 로그 파일 저장 경로
	- `LOG_BACKUP_COUNT` — 로그 회전 보관 일수 (기본 30)

	예시 `.env`:

	```env
	SLACK_BOT_TOKEN=xoxb-...
	SLACK_SIGNING_SECRET=...
	CHANNEL_ID_STOCK=C01234567
	URL_STOCKBOT=https://stockbot.example.com
	URL_TRADING_JOURNAL=https://journal.example.com
	LOG_DIR=./logs
	```

3. 서버 실행 (개발용)

	```bash
	uvicorn apps.main:api --host 0.0.0.0 --port 8000 --reload
	```

	프로덕션에서는 도커 또는 별도의 ASGI 서버 설정을 사용하는 것을 권장합니다.

4. 슬랙 앱 설정
- Events API의 Request URL을 `https://<your-host>/slack/events`로 설정
- `app_mention`, `message.channels` 등 필요한 이벤트를 구독

## 명령어 형식 (요약)

- 기본 키워드: `잔고`, `지수`, `폐기`, `매수`, `매도`, `목록`, `종목`, `주소`, `도움말`
- 단계형 예시: `@bot 종목` → `추가` → `종목추가/종목명/별칭/...`
- 슬래시 형식 예시: `종목추가/삼성전자/ss/기본/true/KRX/005930/1/false/월,수,금`

내부적으로는 apps.main.handle_stock_channel 이 메시지를 파싱하여 URL_STOCKBOT으로 HTTP 요청을 보냅니다.

## 관련 프로젝트

- stock_bot: 실제 주문·조회·매매일지 기록을 담당하는 FastAPI 백엔드
- trading_journal: 기록된 매매 내역을 웹에서 보여주는 Django 앱
