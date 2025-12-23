import logging
import os
import time
import requests
from threading import Lock
from slack_bolt.adapter.fastapi import SlackRequestHandler
from slack_bolt import App
from fastapi import FastAPI, Request
from .logging_config import get_logger, setup_logging


# 로깅 설정을 애플리케이션의 가장 초반에 적용합니다.
setup_logging()
logger = get_logger(__name__)

BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN")
SIGNING_SECRET = os.environ.get("SLACK_SIGNING_SECRET")
CHANNEL_ID_STOCK = os.environ.get("CHANNEL_ID_STOCK")
URL_STOCKBOT=os.environ.get("URL_STOCKBOT")
URL_TRADING_JOURNAL=os.environ.get("URL_TRADING_JOURNAL")

# 정리: 환경변수로 받은 URL의 끝에 불필요한 슬래시가 있으면 제거
if URL_STOCKBOT:
  URL_STOCKBOT = URL_STOCKBOT.rstrip('/')
if URL_TRADING_JOURNAL:
  URL_TRADING_JOURNAL = URL_TRADING_JOURNAL.rstrip('/')


# 1. 슬랙 앱 초기화 (토큰과 서명 비밀 사용)
app = App(
  token=BOT_TOKEN,
  signing_secret=SIGNING_SECRET
)

# 2. FastAPI 앱 초기화
api = FastAPI()
app_handler = SlackRequestHandler(app)


# test endpoint
@api.get("/")
def read_root():
	return {"message": "Slackbot API is running."}


# 3. FastAPI 엔드포인트 설정 (슬랙의 Request URL로 지정될 곳)
@api.post("/slack/events")
async def slack_events(req: Request):
  return await app_handler.handle(req)


# 명령어를 depth 단위로 처리하기 위해서 딕셔너리를 사용
# 여기서 명령어란 슬랙 메시지로 들어온 내용에서 추출한 message_text 를 말한다.
# depth가 있는 명령어는 한 번에 입력하기 어려울 수 있어서
# 단계별로 입력하기 위해 이전에 입력했던 명령어가 뭔지 기억을 해야 한다.
# 예를 들어, 종목추가는 종목 -> 추가 -> 종목명/... 순서로 입력해서 처리하도록 한다.
# 그러려면 입력이 들어온 채널에서 어떤 명령이 진행중인지를 알아야 한다.
# In-memory 상태 저장소: 채널(또는 채널+사용자)별로 단계(step)와 수집된 데이터(data)를 보관합니다.
# 단일 프로세스(개인 사용)에 적합하며 TTL과 락으로 기본 안전성을 제공합니다.
STATE_TTL = 60 * 5  # 기본 만료 시간(초) — 5분
state_store = {}  # key -> {cmd, step, data, expires_at}
state_lock = Lock()

def _state_key(channel_id, user_id=None):
  """키 생성: 멀티채널/멀티유저 구분을 위해 채널:유저 형식 사용."""
  return f"{channel_id}:{user_id}" if user_id else str(channel_id)

def set_state(channel_id, user_id, cmd, step=0, data=None, ttl=STATE_TTL):
  """새 상태를 설정하거나 덮어씁니다."""
  if data is None:
    data = {}
  key = _state_key(channel_id, user_id)
  expires = time.time() + ttl
  with state_lock:
    # fields_by_step: 각 단계(step)에 의해 추가된 필드명을 추적합니다.
    state_store[key] = {"cmd": cmd, "step": step, "data": data, "fields_by_step": {}, "expires_at": expires}

def get_state(channel_id, user_id):
  """현재 상태를 반환합니다. 만료되었으면 제거 후 None 반환."""
  key = _state_key(channel_id, user_id)
  with state_lock:
    s = state_store.get(key)
    if not s:
      return None
    if s.get("expires_at", 0) < time.time():
      # 만료된 상태 정리
      del state_store[key]
      return None
    # 반환 전에 원본을 건드리지 않도록 복사본을 반환
    return {"cmd": s["cmd"], "step": s["step"], "data": dict(s["data"]), "expires_at": s["expires_at"]}

def update_state(channel_id, user_id, step=None, data=None, added_keys=None, ttl=STATE_TTL):
  """기존 상태를 업데이트합니다.

  added_keys: 이번 업데이트로 추가되거나 갱신된 데이터 키들의 리스트입니다. 이 정보를
  fields_by_step에 기록하면 이후 step_back 시 해당 키만 제거할 수 있습니다.
  """
  key = _state_key(channel_id, user_id)
  with state_lock:
    s = state_store.get(key)
    if not s:
      return None
    if data:
      s["data"].update(data)
    if added_keys:
      fb = s.setdefault("fields_by_step", {})
      cur_step = step if step is not None else s.get("step", 0)
      fb.setdefault(cur_step, [])
      # avoid duplicates
      for k in added_keys:
        if k not in fb[cur_step]:
          fb[cur_step].append(k)
    if step is not None:
      s["step"] = step
    s["expires_at"] = time.time() + ttl
    return {"cmd": s["cmd"], "step": s["step"], "data": dict(s["data"]), "expires_at": s["expires_at"], "fields_by_step": dict(s.get("fields_by_step", {}))}

def clear_state(channel_id, user_id):
  """상태를 삭제합니다(완료 또는 취소 시)."""
  key = _state_key(channel_id, user_id)
  with state_lock:
    state_store.pop(key, None)

def step_back_state(channel_id, user_id):
  """현재 상태의 단계를 한 단계 위로 이동시킵니다. 성공하면 새로운 상태 딕셔너리 반환, 실패하면 None 반환."""
  key = _state_key(channel_id, user_id)
  with state_lock:
    s = state_store.get(key)
    if not s:
      return None
    cur = s.get('step', 0)
    if cur <= 0:
      # 이미 최상위
      return {"cmd": s["cmd"], "step": s["step"], "data": dict(s["data"]), "fields_by_step": dict(s.get("fields_by_step", {})), "expires_at": s.get("expires_at")}

    # remove keys that were added at current step
    fb = s.get('fields_by_step', {})
    keys_to_remove = fb.get(cur, [])
    for k in keys_to_remove:
      s["data"].pop(k, None)
    # remove the record for this step
    if cur in fb:
      fb.pop(cur, None)

    s['step'] = cur - 1
    s['expires_at'] = time.time() + STATE_TTL
    return {"cmd": s["cmd"], "step": s["step"], "data": dict(s["data"]), "fields_by_step": dict(fb), "expires_at": s["expires_at"]}

def cleanup_expired():
  """만료된 상태들을 정리하는 유틸(원하면 주기적으로 호출 가능)."""
  now = time.time()
  with state_lock:
    expired = [k for k, v in state_store.items() if v.get("expires_at", 0) < now]
    for k in expired:
      del state_store[k]


def normalize_order_days(raw):
  """입력된 주문요일 문자열(또는 리스트)을 정규화하여 영어 3문자 코드 리스트로 반환합니다.

  허용 입력 예:
  - 문자열: "월,수,금"
  - 리스트: ["월","수"]
  - 이미 영어인 경우: "mon,tue" 또는 ["MON","TUE"]
  반환값: ['mon','wed','fri'] 또는 None
  """
  if not raw:
    return None
  # 입력을 리스트로 맞추기
  if isinstance(raw, str):
    parts = [p.strip() for p in raw.split(',') if p.strip()]
  else:
    parts = [p.strip() for p in raw if isinstance(p, str) and p.strip()]

  if not parts:
    return None

  kor_map = {
    '월': 'mon', '월요일': 'mon',
    '화': 'tue', '화요일': 'tue',
    '수': 'wed', '수요일': 'wed',
    '목': 'thu', '목요일': 'thu',
    '금': 'fri', '금요일': 'fri',
    '토': 'sat', '토요일': 'sat',
    '일': 'sun', '일요일': 'sun',
  }
  eng_map = {
    'mon': 'mon', 'monday': 'mon',
    'tue': 'tue', 'tues': 'tue', 'tuesday': 'tue',
    'wed': 'wed', 'wednesday': 'wed',
    'thu': 'thu', 'thur': 'thu', 'thurs': 'thu', 'thursday': 'thu',
    'fri': 'fri', 'friday': 'fri',
    'sat': 'sat', 'saturday': 'sat',
    'sun': 'sun', 'sunday': 'sun',
  }

  out = []
  for p in parts:
    key = p.strip()
    if not key:
      continue
    # 빠른 방어: 사용자가 실수로 boolean 값을 넣는 경우(skip)
    kl = key.lower()
    if kl in ("true", "false", "t", "f", "yes", "no", "y", "n"):
      # likely a misplaced boolean flag (e.g. 'false'), skip it
      continue
    # 한글 매핑 우선
    if key in kor_map:
      out.append(kor_map[key])
      continue
    # 한글 축약(예: '월,화' 등에서 한 글자에도 대응)
    k = key[0]
    if k in kor_map:
      out.append(kor_map[k])
      continue
    # 영어 매핑
    if kl in eng_map:
      out.append(eng_map[kl])
      continue
    # fallback: 소문자 약어(3글자) 사용
    out.append(kl[:3].lower())

  return out if out else None


# ----- Stock channel handlers (split into small functions) -----
def handle_balance(say, logger):
  say(f"Stockbot에 잔고 조회를 요청합니다.")
  try:
    requests.get(f"{URL_STOCKBOT}/stocks/balance", timeout=5)
  except requests.exceptions.RequestException as e:
    logger.error(f"Stockbot 요청 중 오류 발생: {e}")


def handle_indices(say, logger):
  say(f"Stockbot에 지수 조회를 요청합니다.")
  try:
    requests.get(f"{URL_STOCKBOT}/stocks/indices", timeout=5)
  except requests.exceptions.RequestException as e:
    logger.error(f"Stockbot 요청 중 오류 발생: {e}")


def handle_revoke(say, logger):
  say(f"Stockbot에 액세스 토큰 폐기를 요청합니다.")
  try:
    requests.post(f"{URL_STOCKBOT}/stocks/access-token/revocation", timeout=5)
  except requests.exceptions.RequestException as e:
    logger.error(f"Stockbot 요청 중 오류 발생: {e}")


def handle_list(channel, user, message_text, say, logger):
  # inline params supported: 그룹: / 별칭:
  if "그룹:" in message_text or "별칭:" in message_text:
    group = None
    alias = None
    if "그룹:" in message_text:
      group = message_text.split("그룹:")[-1].strip()
    if "별칭:" in message_text:
      alias = message_text.split("별칭:")[-1].strip()
    say(f"Stockbot에 등록된 종목 리스트를 요청합니다.")
    try:
      params = {}
      if group:
        params["group"] = group
      if alias:
        params["alias"] = alias
      requests.get(f"{URL_STOCKBOT}/stocks/json", params=params, timeout=5)
    except requests.exceptions.RequestException as e:
      logger.error(f"Stockbot 요청 중 오류 발생: {e}")
    return

  # stateful flow
  s = get_state(channel, user)
  cmd = s.get('cmd') if s else None
  if s and s.get("cmd") == "목록":
    step = s["step"]
    if step == 0:
      # 메시지는 그룹명(혹은 '없음')
      group = None if message_text.lower() in ("없음", "none", "skip", "-", "0") else message_text
      update_state(channel, user, step=1, data={"group": group}, added_keys=["group"])
      say("별칭을 입력하세요 (없으면 '없음' 입력). 취소하려면 '취소' 입력")
      return
    
    elif step == 1:
      if message_text.lower() == '취소':
        clear_state(channel, user)
        say("목록 요청이 취소되었습니다.")
        return
      alias = None if message_text.lower() in ("없음", "none", "skip", "-", "0") else message_text
      data = s.get("data", {})
      params = {}
      if data.get("group"):
        params["group"] = data.get("group")
      if alias:
        params["alias"] = alias
      say(f"Stockbot에 등록된 종목 리스트를 요청합니다.")
      try:
        requests.get(f"{URL_STOCKBOT}/stocks/json", params=params, timeout=5)
      except requests.exceptions.RequestException as e:
        logger.error(f"Stockbot 요청 중 오류 발생: {e}")
      clear_state(channel, user)
      return

  # 시작
  set_state(channel, user, "목록", step=0, data={})
  say("목록 요청을 단계별로 처리합니다.\n먼저 그룹명을 입력하세요(없으면 '없음').\n취소하려면 '취소'를 입력하세요.")


def handle_stock(channel, user, message_text, say, logger):
  # 현재 상태를 미리 읽어둡니다 (inline 처리 시 step/fields_by_step 기록에 사용)
  s = get_state(channel, user)

  # If message uses slash-form (single-line), handle immediately (reuse existing logic)
  if '/' in message_text and any(message_text.startswith(k) for k in ("종목추가", "종목수정", "종목별칭", "종목삭제")):
    # reuse the inline parsing already present in the file by delegating to the same code paths
    # For simplicity, emulate by calling the main handler logic: craft a mini-dispatch
    parts = [p.strip() for p in message_text.split('/')]
    cmd = parts[0]
    # Call the existing inline handlers by reusing code: we replicate minimal behavior here
    if cmd.startswith("종목추가"):
      # build payload as before
      stock_name = parts[1] if len(parts) > 1 else None
      alias_val = parts[2] if len(parts) > 2 else None
      group_val = parts[3] if len(parts) > 3 else None
      order_val = parts[4].lower() == 'true' if len(parts) > 4 and parts[4] else False
      market = parts[5] if len(parts) > 5 else None
      stock_code = parts[6] if len(parts) > 6 else None
      order_quantity = None
      if len(parts) > 7 and parts[7]:
        try:
          order_quantity = int(parts[7])
        except ValueError:
          order_quantity = None
      add_by_profit = parts[8].lower() == 'true' if len(parts) > 8 and parts[8] else False
      raw_order_days = parts[9] if len(parts) > 9 and parts[9] else None
      order_days = normalize_order_days(raw_order_days)
      payload = {}
      if stock_name:
        payload['stock_name'] = stock_name
      if alias_val:
        payload['alias'] = alias_val
      if group_val:
        payload['group'] = group_val
      payload['order'] = order_val
      if market:
        payload['market'] = market
      if stock_code:
        payload['stock_code'] = stock_code
      if order_quantity is not None:
        payload['order_quantity'] = order_quantity
      payload['add_by_profit'] = add_by_profit
      if order_days is not None:
        payload['order_days'] = order_days
      try:
        # 현재 상태가 존재하면 이 단계에서 추가된 키들을 기록합니다.
        if s:
          update_state(channel, user, step=s.get('step', 0), data=payload, added_keys=list(payload.keys()))
        say("Stockbot에 종목 추가를 요청합니다.")
        # 전송 전 payload를 로깅
        logger.info(f"종목추가 payload: {payload}")
        response = requests.post(f"{URL_STOCKBOT}/stocks/json", json=payload, timeout=5)
        logger.info(f"Stockbot 응답 상태: {response.status_code}, 본문: {response.text}")
        if response.status_code >= 400:
          # 사용자에게 문제를 알리고 payload와 응답을 보여줌
          say(f"Stockbot 응답 오류 {response.status_code}: {response.text}")
          say(f"전송된 payload: {payload}\n이전 명령을 올바르게 입력하거나 '취소'를 입력하세요.")
        else:
          # 성공 시 상태 초기화
          clear_state(channel, user)
      except requests.exceptions.RequestException as e:
        logger.error(f"Stockbot 요청 중 오류 발생: {e}")
        say(f"Stockbot 요청 중 네트워크 오류가 발생했습니다: {e}")
      return

    # inline 종목수정 처리
    elif cmd.startswith("종목수정"):
      # parts: [종목수정, alias, order, order_quantity, add_by_profit, order_days]
      alias_val = parts[1] if len(parts) > 1 else None
      order_val = parts[2].lower() == 'true' if len(parts) > 2 and parts[2] else None
      order_quantity = None
      if len(parts) > 3 and parts[3]:
        try:
          order_quantity = int(parts[3])
        except ValueError:
          order_quantity = None
      # 추가주문여부가 4번째 인덱스에 올 수 있음
      add_by_profit = None
      if len(parts) > 4 and parts[4]:
        add_by_profit = parts[4].lower() == 'true'
      raw_order_days = parts[5] if len(parts) > 5 and parts[5] else None
      order_days = normalize_order_days(raw_order_days)

      if not alias_val:
        say("종목수정의 첫번째 필드는 '별칭' 입니다.\n형식: 종목수정/별칭/주문여부/주문수량/추가주문여부/주문요일\n취소하려면 '취소'를 입력하세요.")
        return

      payload = {'alias': alias_val}
      if order_val is not None:
        payload['order'] = order_val
      if order_quantity is not None:
        payload['order_quantity'] = order_quantity
      if add_by_profit is not None:
        payload['add_by_profit'] = add_by_profit
      if order_days is not None:
        payload['order_days'] = order_days

      try:
        if s:
          update_state(channel, user, step=s.get('step', 0), data=payload, added_keys=list(payload.keys()))
        logger.info(f"종목수정 payload: {payload}")
        response = requests.put(f"{URL_STOCKBOT}/stocks/json", json=payload, timeout=5)
        logger.info(f"Stockbot 응답 상태: {response.status_code}, 본문: {response.text}")
        if response.status_code >= 400:
          say(f"Stockbot 응답 오류 {response.status_code}: {response.text}")
          say(f"전송된 payload: {payload}\n이전 명령을 올바르게 입력하거나 '취소'를 입력하세요.")
        else:
          clear_state(channel, user)
      except requests.exceptions.RequestException as e:
        logger.error(f"Stockbot 요청 중 오류 발생: {e}")
        say(f"Stockbot 요청 중 네트워크 오류가 발생했습니다: {e}")
      return

    # inline 종목별칭 처리
    elif cmd.startswith("종목별칭"):
      # parts: [종목별칭, stock_code, alias]
      stock_code = parts[1] if len(parts) > 1 else None
      alias_val = parts[2] if len(parts) > 2 else None
      if not stock_code or not alias_val:
        say("종목별칭 형식은 '종목별칭/종목코드/별칭' 입니다.\n취소하려면 '취소'를 입력하세요.")
        return
      payload = {'stock_code': stock_code, 'alias': alias_val}
      try:
        if s:
          update_state(channel, user, step=s.get('step', 0), data=payload, added_keys=list(payload.keys()))
        logger.info(f"종목별칭 payload: {payload}")
        response = requests.put(f"{URL_STOCKBOT}/stocks/json/alias", json=payload, timeout=5)
        logger.info(f"Stockbot 응답 상태: {response.status_code}, 본문: {response.text}")
        if response.status_code >= 400:
          say(f"Stockbot 응답 오류 {response.status_code}: {response.text}")
          say(f"전송된 payload: {payload}\n이전 명령을 올바르게 입력하거나 '취소'를 입력하세요.")
        else:
          clear_state(channel, user)
      except requests.exceptions.RequestException as e:
        logger.error(f"Stockbot 요청 중 오류 발생: {e}")
        say(f"Stockbot 요청 중 네트워크 오류가 발생했습니다: {e}")
      return

    # inline 종목삭제 처리
    elif cmd.startswith("종목삭제"):
      # parts: [종목삭제, alias]
      alias_val = parts[1] if len(parts) > 1 else None
      if not alias_val:
        say("종목삭제 형식은 '종목삭제/별칭' 입니다.\n취소하려면 '취소'를 입력하세요.")
        return
      try:
        if s:
          update_state(channel, user, step=s.get('step', 0), data={'alias': alias_val}, added_keys=['alias'])
        logger.info(f"종목삭제 요청 alias: {alias_val}")
        response = requests.delete(f"{URL_STOCKBOT}/stocks/json/{alias_val}", timeout=5)
        logger.info(f"Stockbot 응답 상태: {response.status_code}, 본문: {response.text}")
        if response.status_code >= 400:
          say(f"Stockbot 응답 오류 {response.status_code}: {response.text}")
          say(f"전송된 payload: {{'alias': {alias_val}}}\n이전 명령을 올바르게 입력하거나 '취소'를 입력하세요.")
        else:
          clear_state(channel, user)
      except requests.exceptions.RequestException as e:
        logger.error(f"Stockbot 요청 중 오류 발생: {e}")
        say(f"Stockbot 요청 중 네트워크 오류가 발생했습니다: {e}")
      return

  # If a stateful '종목' flow is active, process basic selection steps
  s = get_state(channel, user)
  cmd = s.get('cmd') if s else None
  if s and cmd and isinstance(cmd, str) and cmd.startswith('종목'):
    # '취소' 입력 시 현재 종목 관련 진행을 취소하고 상태를 초기화합니다.
    if message_text.lower() == '취소':
      clear_state(channel, user)
      say("종목 명령이 취소되었습니다.")
      return
    # If waiting for subcommand (step 0)
    if s.get('step') == 0:
      choice = message_text.strip()
      if choice in ('추가', '수정', '별칭', '삭제'):
        # switch to specific command state and ask the user to provide the full slash payload in one line
        set_state(channel, user, f"종목{choice}", step=1, data={})
        # 상세 입력 형식 안내
        if choice == '추가':
          fmt = "종목추가/종목명/별칭/그룹/주문여부(true|false)/시장(KRX|NXT|SOR)/종목코드/수량/추가주문여부(true|false)/주문요일(콤마로 구분)"
        elif choice == '수정':
          fmt = "종목수정/별칭/주문여부(true|false)/주문수량/추가주문여부(true|false)/주문요일(콤마로 구분)"
        elif choice == '별칭':
          fmt = "종목별칭/종목코드/새 별칭"
        else:  # 삭제
          fmt = "종목삭제/별칭"
        say(f"'{choice}'을(를) 선택했습니다. 전체 입력을 '/'로 구분하여 한 줄로 입력하세요.\n형식: {fmt}\n취소하려면 '취소'를 입력하세요.")
      else:
        say("유효한 옵션이 아닙니다. '추가', '수정', '별칭', '삭제', '취소' 중 하나를 입력하세요.\n취소하려면 '취소'를 입력하세요.")
      return
    elif s.get('step') == 1:
      # expect the full slash-formed line now; reuse inline handling by calling this same function
      # 상태를 바로 지우지 말고, inline 처리에서 update_state가 기록되도록 둔 뒤
      # 호출이 끝나면 여기서 상태를 정리합니다.
      handle_stock(channel, user, message_text, say, logger)
      clear_state(channel, user)
      return

  # No state and not inline -> start 종목 state mode
  set_state(channel, user, '종목', step=0, data={})
  # 간단 형식 안내를 포함한 시작 메시지
  say("종목 관련 단계형 모드를 시작합니다.\n다음에 '추가', '수정', '별칭', '삭제', '취소' 중 하나를 입력하세요.\n취소하려면 '취소'를 입력하세요.")


def handle_stock_channel(body, say, logger):
  event = body.get('event', {})
  channel = event.get('channel')
  user = event.get('user')
  text = event.get('text', '')
  message_text = text.split('>', 1)[-1].strip()

  if not URL_STOCKBOT:
    say("Stockbot URL이 설정되지 않았습니다.")
    return

  s = get_state(channel, user)
  cmd = s.get('cmd') if s else None

  if "잔고" in message_text:
    handle_balance(say, logger)
  elif "지수" in message_text:
    handle_indices(say, logger)
  elif "폐기" in message_text:
    handle_revoke(say, logger)
  elif "목록" in message_text or (s and s.get('cmd') == '목록'):
    handle_list(channel, user, message_text, say, logger)
  elif "종목" in message_text or (cmd and isinstance(cmd, str) and cmd.startswith('종목')):
    handle_stock(channel, user, message_text, say, logger)
  elif "매수" in message_text:
    say(f"준비중입니다.")
  elif "매도" in message_text:
    say(f"준비중입니다.")
  elif "주소" in message_text:
    if not URL_TRADING_JOURNAL:
      say("매매일지 주소가 설정되지 않았습니다.")
    else:
      say(f"매매일지 주소: {URL_TRADING_JOURNAL}")
  elif "도움말" in message_text:
    say("사용 가능한 키워드는 잔고, 지수, 폐기, 매수, 매도, 목록, 종목, 주소 입니다.\n모든 단계에서 '?' 을 입력하면 현재 상태를 확인할 수 있고,\n'..' 을 입력하면 한 단계 위로 이동합니다.")
  else:
    say("등록된 키워드는 다음과 같습니다. 잔고, 지수, 폐기, 매수, 매도, 목록, 종목, 주소, 도움말")

# 4. Bolt 리스너 정의 (이벤트가 발생했을 때 실행될 함수)
@app.event("app_mention")
def handle_app_mentions(body, say, logger):
  # ----------------------------------------
  # body에서 channel과 text를 추출합니다.
  # ----------------------------------------
  channel = body.get('event', {}).get('channel')
  text = body.get('event', {}).get('text')

  logger.info(f"수신된 이벤트 본문: {body}")
  logger.info(f"수신된 채널 ID: {channel}")
  logger.info(f"수신된 전체 텍스트: {text}")

  # -----------------------------------------------------
  # 💡 텍스트 정리: 봇 멘션 부분을 제거하고 실제 메시지만 추출
  # -----------------------------------------------------
  
  # 봇 멘션은 슬랙에서 <@UXXXXXXXX> 형태의 user ID로 변환됩니다.
  # 텍스트의 시작 부분에 있는 봇 멘션 태그와 공백을 제거합니다.
  message_text = text.split(">", 1)[-1].strip()
  logger.info(f"정리된 메시지: {message_text}")


  # '?' 입력 시 현재 상태 조회
  if message_text == "..":
    user = body.get('event', {}).get('user')
    s = get_state(channel, user)
    if not s:
      say("진행중인 명령이 없습니다.")
      return
    # if step is already 0, inform user
    if s.get('step', 0) <= 0:
      say("이미 최상위 단계입니다.")
      return
    new_s = step_back_state(channel, user)
    if not new_s:
      say("단계 이동에 실패했습니다.")
    else:
      say(f"한 단계 위로 이동했습니다. 현재 명령: {new_s.get('cmd')} 단계: {new_s.get('step')}")
    return

  if message_text == "?":
    user = body.get('event', {}).get('user')
    s = get_state(channel, user)
    if not s:
      say("현재 이 채널/사용자에 진행중인 명령이 없습니다.")
    else:
      cmd = s.get('cmd')
      step = s.get('step')
      data = s.get('data')
      say(f"진행중 명령: {cmd}\n단계: {step}\n수집된 데이터: {data}")
    return


  # -----------------------------------------------------
  # 💡 채널 ID 및 메시지 기반 분기 (스톡 채널은 handle_stock_channel로 위임)
  # -----------------------------------------------------
  if channel == CHANNEL_ID_STOCK:
    handle_stock_channel(body, say, logger)
  else:
    say("설정되지 않은 채널입니다.")
