from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.db.models import Sum, F, Case, When, DecimalField, IntegerField
from django.db.models.functions import Coalesce
from .models import Stock, Trade
from decimal import Decimal
import re


def is_mobile(request):
  """User-Agent를 통해 모바일 기기인지 판별"""
  user_agent = request.META.get('HTTP_USER_AGENT', '').lower()
  mobile_keywords = [
    'iphone', 'ipod', 'android', 'mobile', 'blackberry',
    'windows phone', 'opera mini', 'iemobile', 'webos',
    'palm', 'symbian', 'kindle', 'silk'
  ]
  return any(keyword in user_agent for keyword in mobile_keywords)


def get_account_list():
  """계좌 목록 조회"""
  accounts = Stock.objects.values_list('account', flat=True).distinct()
  return list(accounts) if accounts else ['기본 계좌']


def get_stocks_with_aggregates(account=None):
  """
  [N+1 문제 해결] annotate를 사용하여 단일 쿼리로 모든 집계 데이터를 가져옴
  기존: Stock 조회 1번 + 종목당 매수/매도 쿼리 2번 = 1 + 2N번 쿼리
  개선: annotate로 1번의 쿼리로 모든 집계 완료
  """
  queryset = Stock.objects.all()
  if account:
    queryset = queryset.filter(account=account)
  
  return queryset.annotate(
    buy_qty=Coalesce(Sum(
      Case(When(trades__trade_type='BUY', then='trades__quantity')),
      output_field=IntegerField()
    ), 0),
    buy_amt=Coalesce(Sum(
      Case(When(trades__trade_type='BUY', then='trades__amount')),
      output_field=DecimalField()
    ), Decimal('0')),
    sell_qty=Coalesce(Sum(
      Case(When(trades__trade_type='SELL', then='trades__quantity')),
      output_field=IntegerField()
    ), 0),
    sell_amt=Coalesce(Sum(
      Case(When(trades__trade_type='SELL', then='trades__amount')),
      output_field=DecimalField()
    ), Decimal('0')),
  ).filter(buy_qty__gt=0)  # 매수 이력이 있는 종목만


def dashboard(request):
  """종목별 매수 현황 대시보드"""
  # 모바일 기기면 모바일 페이지로 리다이렉트
  if is_mobile(request):
    return redirect('trading_journal:mobile')
  
  # 계좌 필터
  selected_account = request.GET.get('account', '기본 계좌')
  accounts = get_account_list()
  
  # 종목별 누적 매수량, 평단가 계산
  stocks_data = []
  
  # [개선] N+1 문제 해결: annotate로 단일 쿼리 실행
  stocks = get_stocks_with_aggregates(account=selected_account)
  for stock in stocks:
    holding_qty = stock.buy_qty - stock.sell_qty
    avg_price = stock.buy_amt / stock.buy_qty if stock.buy_qty > 0 else Decimal('0')
    current_investment = holding_qty * avg_price  # 현재 투자금액 = 보유수량 × 평균단가
    
    stocks_data.append({
      'id': stock.id,
      'code': stock.code,
      'name': stock.name,
      'buy_quantity': stock.buy_qty,
      'sell_quantity': stock.sell_qty,
      'holding_quantity': holding_qty,
      'average_price': float(avg_price),
      'total_buy_amount': float(stock.buy_amt),
      'total_sell_amount': float(stock.sell_amt),
      'current_investment': float(current_investment),
    })
  
  # [기존 코드 - N+1 문제 발생]
  # stocks = Stock.objects.all()
  # for stock in stocks:
  #   buys = Trade.objects.filter(stock=stock, trade_type='BUY').aggregate(
  #     total_quantity=Sum('quantity'),
  #     total_amount=Sum('amount')
  #   )
  #   sells = Trade.objects.filter(stock=stock, trade_type='SELL').aggregate(
  #     total_quantity=Sum('quantity'),
  #     total_amount=Sum('amount')
  #   )
  #   
  #   buy_qty = buys['total_quantity'] or 0
  #   buy_amt = buys['total_amount'] or Decimal('0')
  #   sell_qty = sells['total_quantity'] or 0
  #   sell_amt = sells['total_amount'] or Decimal('0')
  #   
  #   holding_qty = buy_qty - sell_qty
  #   avg_price = buy_amt / buy_qty if buy_qty > 0 else Decimal('0')
  #   current_investment = holding_qty * avg_price
  #   
  #   if buy_qty > 0:
  #     stocks_data.append({
  #       'id': stock.id,
  #       'code': stock.code,
  #       'name': stock.name,
  #       'buy_quantity': buy_qty,
  #       'sell_quantity': sell_qty,
  #       'holding_quantity': holding_qty,
  #       'average_price': float(avg_price),
  #       'total_buy_amount': float(buy_amt),
  #       'total_sell_amount': float(sell_amt),
  #       'current_investment': float(current_investment),
  #     })
  
  return render(request, 'trading_journal/dashboard.html', {
    'stocks_data': stocks_data,
    'accounts': accounts,
    'selected_account': selected_account,
  })


def mobile(request):
  """모바일용 대시보드"""
  # 계좌 필터
  selected_account = request.GET.get('account', '기본 계좌')
  accounts = get_account_list()
  
  stocks_data = []
  
  # [개선] N+1 문제 해결: annotate로 단일 쿼리 실행
  stocks = get_stocks_with_aggregates(account=selected_account)
  for stock in stocks:
    holding_qty = stock.buy_qty - stock.sell_qty
    avg_price = stock.buy_amt / stock.buy_qty if stock.buy_qty > 0 else Decimal('0')
    current_investment = holding_qty * avg_price
    
    stocks_data.append({
      'id': stock.id,
      'name': stock.name,
      'holding_quantity': holding_qty,
      'average_price': float(avg_price),
      'current_investment': float(current_investment),
    })
  
  # [기존 코드 - N+1 문제 발생]
  # stocks = Stock.objects.all()
  # for stock in stocks:
  #   buys = Trade.objects.filter(stock=stock, trade_type='BUY').aggregate(
  #     total_quantity=Sum('quantity'),
  #     total_amount=Sum('amount')
  #   )
  #   sells = Trade.objects.filter(stock=stock, trade_type='SELL').aggregate(
  #     total_quantity=Sum('quantity')
  #   )
  #   
  #   buy_qty = buys['total_quantity'] or 0
  #   buy_amt = buys['total_amount'] or Decimal('0')
  #   sell_qty = sells['total_quantity'] or 0
  #   
  #   holding_qty = buy_qty - sell_qty
  #   avg_price = buy_amt / buy_qty if buy_qty > 0 else Decimal('0')
  #   current_investment = holding_qty * avg_price
  #   
  #   if buy_qty > 0:
  #     stocks_data.append({
  #       'id': stock.id,
  #       'name': stock.name,
  #       'holding_quantity': holding_qty,
  #       'average_price': float(avg_price),
  #       'current_investment': float(current_investment),
  #     })
  
  return render(request, 'trading_journal/mobile.html', {
    'stocks_data': stocks_data,
    'accounts': accounts,
    'selected_account': selected_account,
  })


def chart_data(request):
  """차트용 JSON 데이터 API"""
  stocks_data = []
  
  # [개선] N+1 문제 해결: annotate로 단일 쿼리 실행
  stocks = get_stocks_with_aggregates()
  for stock in stocks:
    avg_price = stock.buy_amt / stock.buy_qty if stock.buy_qty > 0 else Decimal('0')
    
    stocks_data.append({
      'name': stock.name,
      'quantity': stock.buy_qty,
      'average_price': float(avg_price),
      'total_amount': float(stock.buy_amt),
    })
  
  # [기존 코드 - N+1 문제 발생]
  # stocks = Stock.objects.all()
  # for stock in stocks:
  #   buys = Trade.objects.filter(stock=stock, trade_type='BUY').aggregate(
  #     total_quantity=Sum('quantity'),
  #     total_amount=Sum('amount')
  #   )
  #   
  #   buy_qty = buys['total_quantity'] or 0
  #   buy_amt = buys['total_amount'] or Decimal('0')
  #   avg_price = buy_amt / buy_qty if buy_qty > 0 else Decimal('0')
  #   
  #   if buy_qty > 0:
  #     stocks_data.append({
  #       'name': stock.name,
  #       'quantity': buy_qty,
  #       'average_price': float(avg_price),
  #       'total_amount': float(buy_amt),
  #     })
  
  return JsonResponse({'stocks': stocks_data})


def trade_history(request, stock_id):
  """특정 종목의 매매 내역 API (페이징 처리)"""
  try:
    stock = Stock.objects.get(id=stock_id)
    
    # 페이징 파라미터
    page = int(request.GET.get('page', 1))
    page_size = 10
    
    # 전체 거래 내역
    all_trades = Trade.objects.filter(stock=stock).order_by('-trade_date', '-created_at')
    total_count = all_trades.count()
    total_pages = (total_count + page_size - 1) // page_size  # 올림 계산
    
    # 페이징 적용
    start = (page - 1) * page_size
    end = start + page_size
    trades = all_trades[start:end]
    
    trades_data = []
    for trade in trades:
      trades_data.append({
        'date': trade.trade_date.strftime('%Y-%m-%d'),
        'type': trade.trade_type,
        'type_display': trade.get_trade_type_display(), # type: ignore
        'quantity': trade.quantity,
        'price': float(trade.price),
        'amount': float(trade.amount),
        'memo': trade.memo,
      })
    
    return JsonResponse({
      'stock_name': stock.name,
      'stock_code': stock.code,
      'trades': trades_data,
      'pagination': {
        'current_page': page,
        'total_pages': total_pages,
        'total_count': total_count,
        'page_size': page_size,
        'has_prev': page > 1,
        'has_next': page < total_pages,
      }
    })
  except Stock.DoesNotExist:
    return JsonResponse({'error': '종목을 찾을 수 없습니다.'}, status=404)
