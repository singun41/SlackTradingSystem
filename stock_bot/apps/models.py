from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


class Stock(SQLModel, table=True):
  __tablename__ = "trading_journal_stock" # type: ignore
  # trading_journal django 별도 프로젝트에서 만든 유니크 키이므로 이름도 동일하게 맞춤.
  __table_args__ = (
    UniqueConstraint("account", "code", name="trading_journal_stock_account_code_a2b2c5df_uniq"),
  )

  id: Optional[int] = Field(default=None, primary_key=True)
  account: str = Field(nullable=False, max_length=20)
  code: str = Field(nullable=False, index=True, max_length=20)
  name: str = Field(nullable=False, max_length=100)
  market: str = Field(nullable=False, max_length=20)
  created_at: datetime = Field(nullable=False)
  updated_at: datetime = Field(nullable=False)


class StockRead(SQLModel):
  """Response schema without id and timestamps"""
  code: str
  name: str
  market: str
  account: str


class StockCreate(SQLModel):
  """Schema for creating a new stock"""
  account: str = Field(max_length=20)
  code: str = Field(max_length=20)
  name: str = Field(max_length=100)
  market: str = Field(max_length=20)


class Trade(SQLModel, table=True):
  __tablename__ = "trading_journal_trade" # type: ignore

  id: Optional[int] = Field(default=None, primary_key=True)
  trade_date: date = Field(nullable=False)
  trade_type: str = Field(nullable=False, max_length=4)
  quantity: int = Field(nullable=False, ge=0)
  price: Decimal = Field(nullable=False, max_digits=15, decimal_places=2)
  amount: Decimal = Field(nullable=False, max_digits=20, decimal_places=2)
  memo: str = Field(nullable=False)
  created_at: datetime = Field(nullable=False)
  updated_at: datetime = Field(nullable=False)
  stock_id: int = Field(foreign_key="trading_journal_stock.id", nullable=False)


class TradeRead(SQLModel):
  """Response schema for trade without timestamps"""
  trade_date: date
  trade_type: str
  quantity: int
  price: Decimal
  amount: Decimal
  memo: str
  stock_id: int


class TradeCreate(SQLModel):
  """Schema for creating a new trade"""
  trade_date: date
  trade_type: str = Field(max_length=4)
  quantity: int = Field(ge=0)
  price: Decimal
  memo: str
