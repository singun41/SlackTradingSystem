from django.urls import path
from . import views

app_name = 'trading_journal'

urlpatterns = [
  path('', views.dashboard, name='dashboard'),
  path('mobile/', views.mobile, name='mobile'),
  path('api/chart-data/', views.chart_data, name='chart_data'),
  path('api/trades/<int:stock_id>/', views.trade_history, name='trade_history'),
]
