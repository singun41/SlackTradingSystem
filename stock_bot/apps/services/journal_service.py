from __future__ import annotations

from ..logging_config import get_logger

from datetime import datetime
from typing import List

from sqlmodel import Session, select

from ..models import (
	Stock,
	StockCreate,
	Trade,
	TradeCreate,
)


logger = get_logger(__name__)


class StockAlreadyExistsError(Exception):
	"""Raised when attempting to create a duplicate stock."""


class StockNotFoundError(Exception):
	"""Raised when the requested stock cannot be found."""


def list_stocks(session: Session) -> List[Stock]:
	statement = select(Stock)
	return list(session.exec(statement))


def create_stock(stock_data: StockCreate, session: Session) -> Stock:
	existing = session.exec(
		select(Stock).where(Stock.code == stock_data.code)
	).first()
	if existing:
		raise StockAlreadyExistsError(stock_data.code)

	now = datetime.now()
	db_stock = Stock(
		**stock_data.model_dump(),
		created_at=now,
		updated_at=now,
	)
	session.add(db_stock)
	session.commit()
	session.refresh(db_stock)
	return db_stock


def _get_stock_by_code(stock_code: str, session: Session) -> Stock:
	stock = session.exec(select(Stock).where(Stock.code == stock_code)).first()
	if not stock:
		raise StockNotFoundError(stock_code)
	return stock


def list_trades_by_stock(
	stock_code: str,
	*,
	page: int,
	page_size: int,
	session: Session,
) -> List[Trade]:
	stock = _get_stock_by_code(stock_code, session)
	offset = (page - 1) * page_size
	statement = (
		select(Trade)
		.where(Trade.stock_id == stock.id)
		.order_by(Trade.trade_date.desc())  # type: ignore[attr-defined]
		.offset(offset)
		.limit(page_size)
	)
	return list(session.exec(statement))


def create_trade(
	stock_code: str,
	trade_data: TradeCreate,
	session: Session,
) -> Trade:
	stock = _get_stock_by_code(stock_code, session)
	if stock.id is None:
		raise ValueError("Stock record is missing a primary key")
	calculated_amount = trade_data.quantity * trade_data.price

	now = datetime.now()
	db_trade = Trade(
		**trade_data.model_dump(),
		amount=calculated_amount,
		stock_id=stock.id,
		created_at=now,
		updated_at=now,
	)
	session.add(db_trade)
	session.commit()
	session.refresh(db_trade)
	return db_trade
