from django.db import models


class Stock(models.Model):
  """종목 정보"""
  account = models.CharField(max_length=20, default='기본 계좌', verbose_name='계좌')
  code = models.CharField(max_length=20, verbose_name='종목코드')
  name = models.CharField(max_length=100, verbose_name='종목명')
  market = models.CharField(max_length=20, blank=True, verbose_name='시장')  # KOSPI, KOSDAQ, NYSE 등
  created_at = models.DateTimeField(auto_now_add=True)
  updated_at = models.DateTimeField(auto_now=True)

  class Meta:
    verbose_name = '종목'
    verbose_name_plural = '종목'
    unique_together = ['account', 'code']

  def __str__(self):
    return f"{self.name} ({self.code})"


class Trade(models.Model):
  """매매일지"""
  TRADE_TYPE_CHOICES = [
    ('BUY', '매수'),
    ('SELL', '매도'),
  ]

  stock = models.ForeignKey(Stock, on_delete=models.CASCADE, related_name='trades', verbose_name='종목')
  trade_date = models.DateField(verbose_name='거래일자')
  trade_type = models.CharField(max_length=4, choices=TRADE_TYPE_CHOICES, verbose_name='거래유형')
  quantity = models.PositiveIntegerField(verbose_name='수량')
  price = models.DecimalField(max_digits=15, decimal_places=2, verbose_name='단가')
  amount = models.DecimalField(max_digits=20, decimal_places=2, verbose_name='금액')  # 수량 * 단가
  memo = models.TextField(blank=True, verbose_name='메모')
  created_at = models.DateTimeField(auto_now_add=True)
  updated_at = models.DateTimeField(auto_now=True)

  class Meta:
    verbose_name = '매매내역'
    verbose_name_plural = '매매내역'
    ordering = ['-trade_date', '-created_at']

  def save(self, *args, **kwargs):
    # 금액 자동 계산
    self.amount = self.quantity * self.price
    super().save(*args, **kwargs)

  def __str__(self):
    return f"{self.trade_date} {self.stock.name} {self.get_trade_type_display()} {self.quantity}주" # type: ignore

  @classmethod
  def get_average_price(cls, stock_id):
    """특정 종목의 평균단가 계산 (현재 보유 기준)"""
    from django.db.models import Sum, F
    
    buys = cls.objects.filter(stock_id=stock_id, trade_type='BUY').aggregate(
      total_quantity=Sum('quantity'),
      total_amount=Sum('amount')
    )
    sells = cls.objects.filter(stock_id=stock_id, trade_type='SELL').aggregate(
      total_quantity=Sum('quantity')
    )
    
    buy_qty = buys['total_quantity'] or 0
    buy_amt = buys['total_amount'] or 0
    sell_qty = sells['total_quantity'] or 0
    
    holding_qty = buy_qty - sell_qty
    if holding_qty > 0 and buy_amt > 0:
      return buy_amt / buy_qty  # 단순 평균단가
    return 0