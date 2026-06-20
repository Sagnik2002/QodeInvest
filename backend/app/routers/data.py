"""
Data API Router – Endpoints for managing stock data, company info, and seeding.
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db
from app.models.company import Company
from app.models.stock_price import StockPrice
from app.models.financial_metric import FinancialMetric
from app.services.data_collector import seed_all_data, NIFTY_100_TICKERS

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/data", tags=["data"])

# Track seeding progress
_seed_status = {
    "is_running": False,
    "current_symbol": None,
    "current_index": 0,
    "total": 0,
    "completed": False,
    "stats": None,
    "error": None,
}


def _progress_callback(symbol: str, index: int, total: int):
    """Callback to track seeding progress."""
    _seed_status["current_symbol"] = symbol
    _seed_status["current_index"] = index
    _seed_status["total"] = total


@router.get("/seed-status")
def get_seed_status(db: Session = Depends(get_db)):
    """Check the status of data seeding and database contents."""
    company_count = db.query(func.count(Company.id)).scalar()
    price_count = db.query(func.count(StockPrice.id)).scalar()
    metric_count = db.query(func.count(FinancialMetric.id)).scalar()

    return {
        "database": {
            "companies": company_count,
            "price_records": price_count,
            "metric_records": metric_count,
            "is_seeded": company_count > 0,
        },
        "seed_job": _seed_status,
    }


@router.post("/seed")
def trigger_seed(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    limit: Optional[int] = Query(None, description="Limit number of stocks to seed (for testing)"),
):
    """
    Trigger data collection for all Nifty 100 stocks.
    Runs in the background and progress can be tracked via /seed-status.
    """
    if _seed_status["is_running"]:
        raise HTTPException(status_code=409, detail="Seeding is already in progress")

    tickers = NIFTY_100_TICKERS[:limit] if limit else NIFTY_100_TICKERS

    def seed_task():
        from app.database import SessionLocal
        task_db = SessionLocal()
        try:
            _seed_status["is_running"] = True
            _seed_status["completed"] = False
            _seed_status["error"] = None
            _seed_status["total"] = len(tickers)

            stats = seed_all_data(
                task_db,
                tickers=tickers,
                progress_callback=_progress_callback,
            )

            _seed_status["stats"] = stats
            _seed_status["completed"] = True
            logger.info(f"Seeding completed: {stats}")

        except Exception as e:
            _seed_status["error"] = str(e)
            logger.error(f"Seeding failed: {e}", exc_info=True)
        finally:
            _seed_status["is_running"] = False
            task_db.close()

    background_tasks.add_task(seed_task)

    return {
        "message": f"Seeding started for {len(tickers)} stocks",
        "total_tickers": len(tickers),
    }


@router.get("/companies")
def list_companies(
    db: Session = Depends(get_db),
    sector: Optional[str] = None,
    search: Optional[str] = None,
):
    """List all companies with optional filtering."""
    query = db.query(Company)

    if sector:
        query = query.filter(Company.sector == sector)

    if search:
        query = query.filter(
            Company.name.ilike(f"%{search}%") | Company.symbol.ilike(f"%{search}%")
        )

    companies = query.order_by(Company.name).all()

    return [
        {
            "id": c.id,
            "symbol": c.symbol,
            "name": c.name,
            "sector": c.sector,
            "industry": c.industry,
            "market_cap": c.market_cap,
        }
        for c in companies
    ]


@router.get("/companies/{company_id}/prices")
def get_company_prices(
    company_id: int,
    db: Session = Depends(get_db),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    """Get historical price data for a specific company."""
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    query = db.query(StockPrice).filter(StockPrice.company_id == company_id)

    if start_date:
        query = query.filter(StockPrice.date >= start_date)
    if end_date:
        query = query.filter(StockPrice.date <= end_date)

    prices = query.order_by(StockPrice.date).all()

    return {
        "company": {"id": company.id, "symbol": company.symbol, "name": company.name},
        "prices": [
            {
                "date": p.date.isoformat(),
                "open": float(p.open) if p.open else None,
                "high": float(p.high) if p.high else None,
                "low": float(p.low) if p.low else None,
                "close": float(p.close),
                "volume": p.volume,
            }
            for p in prices
        ],
    }


@router.get("/companies/{company_id}/metrics")
def get_company_metrics(
    company_id: int,
    db: Session = Depends(get_db),
):
    """Get fundamental financial metrics for a specific company."""
    company = db.query(Company).filter(Company.id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail="Company not found")

    metrics = (
        db.query(FinancialMetric)
        .filter(FinancialMetric.company_id == company_id)
        .order_by(FinancialMetric.fiscal_year.desc())
        .all()
    )

    return {
        "company": {"id": company.id, "symbol": company.symbol, "name": company.name},
        "metrics": [
            {
                "fiscal_year": m.fiscal_year,
                "quarter": m.quarter,
                "revenue": float(m.revenue) if m.revenue else None,
                "net_profit": float(m.net_profit) if m.net_profit else None,
                "total_assets": float(m.total_assets) if m.total_assets else None,
                "total_equity": float(m.total_equity) if m.total_equity else None,
                "total_debt": float(m.total_debt) if m.total_debt else None,
                "roce": float(m.roce) if m.roce else None,
                "roe": float(m.roe) if m.roe else None,
                "pe_ratio": float(m.pe_ratio) if m.pe_ratio else None,
                "pb_ratio": float(m.pb_ratio) if m.pb_ratio else None,
                "eps": float(m.eps) if m.eps else None,
                "debt_to_equity": float(m.debt_to_equity) if m.debt_to_equity else None,
                "current_ratio": float(m.current_ratio) if m.current_ratio else None,
                "dividend_yield": float(m.dividend_yield) if m.dividend_yield else None,
                "market_cap": float(m.market_cap) if m.market_cap else None,
            }
            for m in metrics
        ],
    }


@router.get("/sectors")
def list_sectors(db: Session = Depends(get_db)):
    """Get list of unique sectors."""
    sectors = (
        db.query(Company.sector)
        .filter(Company.sector.isnot(None))
        .distinct()
        .order_by(Company.sector)
        .all()
    )
    return [s[0] for s in sectors]
