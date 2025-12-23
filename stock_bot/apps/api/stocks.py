from fastapi import APIRouter, Depends, HTTPException
from ..logging_config import get_logger
from sqlmodel import Session
from typing import Optional
from pydantic import BaseModel

from ..database import get_session
from ..models import (
	StockRead,
	StockCreate,
	TradeRead,
	TradeCreate
)
from ..services import (
	journal_service,
	auth_service,
	scan_service,
	index_service,
	order_service,
)

router = APIRouter(prefix="/stocks", tags=["stocks"])

logger = get_logger(__name__)

@router.get("/", response_model=list[StockRead])
def read_stocks(session: Session = Depends(get_session)):
	return journal_service.list_stocks(session)


@router.post("/", response_model=StockRead)
def create_stock(stock: StockCreate, session: Session = Depends(get_session)):
	try:
		return journal_service.create_stock(stock, session)
	except journal_service.StockAlreadyExistsError as exc:
		raise HTTPException(
			status_code=400,
			detail=f"Stock with code '{stock.code}' already exists",
		) from exc


@router.get("/trade/{stock_code}", response_model=list[TradeRead])
def read_trades_by_stock(
	stock_code: str, 
	page: int = 1, 
	page_size: int = 5,
	session: Session = Depends(get_session)
):
	try:
		return journal_service.list_trades_by_stock(
			stock_code,
			page=page,
			page_size=page_size,
			session=session,
		)
	except journal_service.StockNotFoundError as exc:
		raise HTTPException(
			status_code=404,
			detail=f"Stock with code '{stock_code}' not found",
		) from exc


@router.post("/trade/{stock_code}", response_model=TradeRead)
def create_trade(stock_code: str, trade: TradeCreate, session: Session = Depends(get_session)):
	"""
	json body example:
	
	{
		"trade_date": "2025-12-08",
		"trade_type": "BUY",
		"quantity": 10,
		"price": 70000,
		"memo": "메모 내용"
	}
	"""
	try:
		return journal_service.create_trade(stock_code, trade, session)
	except journal_service.StockNotFoundError as exc:
		raise HTTPException(
			status_code=404,
			detail=f"Stock with code '{stock_code}' not found",
		) from exc
	except ValueError as exc:
		raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/balance", status_code=202)
def trigger_balance_report():
	"""Trigger a Slack notification containing the latest account balance."""
	success = scan_service.send_stock_balance_to_slack()
	if not success:
		raise HTTPException(
			status_code=502,
			detail="Failed to send balance report to Slack",
		)
	return {"detail": "Balance report sent to Slack"}


@router.get("/indices", status_code=202)
def trigger_korea_indices():
	"""Trigger a Slack notification containing Korea index data."""
	success = index_service.send_korea_indices_to_slack()
	if not success:
		raise HTTPException(
			status_code=502,
			detail="Failed to send Korea indices to Slack",
		)
	return {"detail": "Korea indices sent to Slack"}


@router.post("/access-token/revocation", status_code=202)
def revoke_access_token():
	"""Revoke stored access token (calls auth_service.revoke_access_token)."""
	success = auth_service.revoke_access_token()
	if not success:
		raise HTTPException(
			status_code=502,
			detail="Failed to revoke access token",
		)
	return {"detail": "Access token revoked"}


@router.get("/json", status_code=202)
def send_registered_stocks_json(
	group: Optional[str] = None, alias: Optional[str] = None
):
	"""Trigger sending registered order stocks to Slack via order_service."""
	success = order_service.send_order_stocks_to_slack(group=group, alias=alias)
	if not success:
		raise HTTPException(
			status_code=502,
			detail="Failed to send registered stocks to Slack",
		)
	return {"detail": "Registered stocks sent to Slack"}


class OrderStockCreate(BaseModel):
	stock_name: str
	alias: str
	group: str
	order: bool
	market: str
	stock_code: str
	order_quantity: int
	add_by_profit: bool
	order_days: list[str] = []


@router.post("/json", status_code=201)
def add_registered_stock(payload: OrderStockCreate):
	"""Add a registered order stock (calls `order_service.add_order_stock`)."""
	success = order_service.add_order_stock(
		stock_name=payload.stock_name,
		alias=payload.alias,
		group=payload.group,
		order=payload.order,
		market=payload.market,
		stock_code=payload.stock_code,
		order_quantity=payload.order_quantity,
		add_by_profit=payload.add_by_profit,
		order_days=payload.order_days,
	)
	if not success:
		raise HTTPException(
			status_code=502,
			detail="Failed to add order stock",
		)
	return {"detail": "Order stock added"}


class UpdateOrderStock(BaseModel):
	alias: str
	order: bool
	order_quantity: int
	group: Optional[str] = None
	market: Optional[str] = None
	stock_name: Optional[str] = None
	stock_code: Optional[str] = None
	add_by_profit: Optional[bool] = None
	order_days: Optional[list[str]] = None


@router.put("/json", status_code=200)
def update_registered_stock(payload: UpdateOrderStock):
	"""Update an existing registered order stock (calls `order_service.update_order_stock`)."""
	success = order_service.update_order_stock(
		alias=payload.alias,
		order=payload.order,
		order_quantity=payload.order_quantity,
		group=payload.group,
		market=payload.market,
		stock_name=payload.stock_name,
		stock_code=payload.stock_code,
		add_by_profit=payload.add_by_profit,
		order_days=payload.order_days,
	)
	if not success:
		raise HTTPException(
			status_code=502,
			detail="Failed to update order stock",
		)
	return {"detail": "Order stock updated"}


@router.delete("/json/{alias}", status_code=200)
def delete_registered_stock(alias: str):
	"""Delete a registered order stock by alias (calls `order_service.remove_order_stock`)."""
	success = order_service.remove_order_stock(alias)
	if not success:
		raise HTTPException(
			status_code=502,
			detail="Failed to remove order stock",
		)
	return {"detail": "Order stock removed"}


class UpdateAliasPayload(BaseModel):
	stock_code: str
	alias: str


@router.put("/json/alias", status_code=200)
def update_registered_stock_alias(payload: UpdateAliasPayload):
	"""Update alias for a registered order stock by stock_code.

	Calls `order_service.update_order_stock_alias(stock_code, alias)`.
	"""
	success = order_service.update_order_stock_alias(payload.stock_code, payload.alias)
	if not success:
		raise HTTPException(
			status_code=502,
			detail="Failed to update order stock alias",
		)
	return {"detail": "Order stock alias updated"}
