from django.contrib import admin
from .models import Stock, Trade


@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
  list_display = ['code', 'name', 'market', 'created_at']
  search_fields = ['code', 'name']
  list_filter = ['market']


@admin.register(Trade)
class TradeAdmin(admin.ModelAdmin):
  list_display = ['trade_date', 'stock', 'trade_type', 'quantity', 'price', 'amount']
  search_fields = ['stock__name', 'stock__code']
  list_filter = ['trade_type', 'trade_date']
  date_hierarchy = 'trade_date'
