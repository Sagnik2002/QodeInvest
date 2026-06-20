"""
Data Collector Service – Fetches stock price and fundamental data from Yahoo Finance
for 100+ NSE-listed Indian companies and stores it in the database.
"""
import logging
import time
from datetime import datetime, date
from typing import List, Optional

import numpy as np
import pandas as pd
import yfinance as yf
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.models.company import Company
from app.models.stock_price import StockPrice
from app.models.financial_metric import FinancialMetric

logger = logging.getLogger(__name__)

# Nifty 100 components (NSE tickers with .NS suffix for Yahoo Finance)
NIFTY_100_TICKERS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "INFY.NS", "ICICIBANK.NS",
    "HINDUNILVR.NS", "SBIN.NS", "BHARTIARTL.NS", "ITC.NS", "KOTAKBANK.NS",
    "LT.NS", "AXISBANK.NS", "ASIANPAINT.NS", "MARUTI.NS", "SUNPHARMA.NS",
    "TITAN.NS", "BAJFINANCE.NS", "DMART.NS", "NESTLEIND.NS", "ULTRACEMCO.NS",
    "WIPRO.NS", "HCLTECH.NS", "POWERGRID.NS", "NTPC.NS", "TATAMOTORS.NS",
    "M&M.NS", "ONGC.NS", "JSWSTEEL.NS", "TATASTEEL.NS", "ADANIENT.NS",
    "ADANIPORTS.NS", "TECHM.NS", "HDFCLIFE.NS", "BAJAJFINSV.NS", "SBILIFE.NS",
    "COALINDIA.NS", "GRASIM.NS", "BRITANNIA.NS", "CIPLA.NS", "DRREDDY.NS",
    "DIVISLAB.NS", "EICHERMOT.NS", "HEROMOTOCO.NS", "BPCL.NS", "IOC.NS",
    "INDUSINDBK.NS", "APOLLOHOSP.NS", "TATACONSUM.NS", "DABUR.NS", "GODREJCP.NS",
    "PIDILITIND.NS", "HAVELLS.NS", "SIEMENS.NS", "ABB.NS", "AMBUJACEM.NS",
    "ACC.NS", "SHREECEM.NS", "BERGEPAINT.NS", "MCDOWELL-N.NS", "COLPAL.NS",
    "MARICO.NS", "TORNTPHARM.NS", "LUPIN.NS", "AUROPHARMA.NS", "BIOCON.NS",
    "BANKBARODA.NS", "PNB.NS", "CANBK.NS", "ICICIPRULI.NS", "NAUKRI.NS",
    "TRENT.NS", "ZOMATO.NS", "INDIGO.NS", "DLF.NS", "BAJAJ-AUTO.NS",
    "HINDALCO.NS", "VEDL.NS", "GAIL.NS", "TATAPOWER.NS", "ADANIGREEN.NS",
    "JINDALSTEL.NS", "PEL.NS", "MUTHOOTFIN.NS", "CHOLAFIN.NS", "SHRIRAMFIN.NS",
    "MAXHEALTH.NS", "LICI.NS", "IRCTC.NS", "HAL.NS", "BEL.NS",
    "LTIM.NS", "PERSISTENT.NS", "COFORGE.NS", "MPHASIS.NS", "PIIND.NS",
    "SRF.NS", "PAGEIND.NS", "VOLTAS.NS", "POLYCAB.NS", "SOLARINDS.NS",
    "TVSMOTOR.NS", "MRF.NS", "BOSCHLTD.NS", "CUMMINSIND.NS", "SCHAEFFLER.NS",
]

# Nifty 50 benchmark ticker
NIFTY50_TICKER = "^NSEI"


def _safe_float(val) -> Optional[float]:
    """Safely convert a value to float, returning None for NaN/inf."""
    if val is None:
        return None
    try:
        f = float(val)
        if np.isnan(f) or np.isinf(f):
            return None
        return round(f, 4)
    except (ValueError, TypeError):
        return None


def _safe_int(val) -> Optional[int]:
    """Safely convert a value to int."""
    if val is None:
        return None
    try:
        f = float(val)
        if np.isnan(f) or np.isinf(f):
            return None
        return int(f)
    except (ValueError, TypeError):
        return None


def fetch_and_store_company(db: Session, symbol: str) -> Optional[Company]:
    """
    Fetch company info from Yahoo Finance and upsert into the database.
    Returns the Company object or None if fetch fails.
    """
    try:
        ticker = yf.Ticker(symbol)
        info = ticker.info

        # Check for valid data using name fields (regularMarketPrice is often None for NSE stocks)
        company_name = info.get("longName") or info.get("shortName") or info.get("underlyingSymbol")
        if not info or not company_name:
            logger.warning(f"No data available for {symbol}, skipping.")
            return None

        # Check if company already exists
        company = db.query(Company).filter(Company.symbol == symbol).first()
        if company:
            company.name = info.get("longName") or info.get("shortName") or symbol.replace(".NS", "")
            company.sector = info.get("sector")
            company.industry = info.get("industry")
            company.market_cap = _safe_int(info.get("marketCap"))
        else:
            company = Company(
                symbol=symbol,
                name=info.get("longName") or info.get("shortName") or symbol.replace(".NS", ""),
                sector=info.get("sector"),
                industry=info.get("industry"),
                market_cap=_safe_int(info.get("marketCap")),
            )
            db.add(company)

        db.flush()
        return company

    except Exception as e:
        logger.error(f"Error fetching company info for {symbol}: {e}")
        return None


def fetch_and_store_prices(
    db: Session,
    company: Company,
    start_date: str = "2015-01-01",
    end_date: Optional[str] = None,
) -> int:
    """
    Fetch OHLCV price data from Yahoo Finance and upsert into database.
    Returns the number of rows inserted.
    """
    if end_date is None:
        end_date = date.today().isoformat()

    try:
        ticker = yf.Ticker(company.symbol)
        df = ticker.history(start=start_date, end=end_date, auto_adjust=False)

        if df.empty:
            logger.warning(f"No price data for {company.symbol}")
            return 0

        count = 0
        for idx, row in df.iterrows():
            price_date = idx.date() if hasattr(idx, "date") else idx

            # Check existence to avoid unique constraint violation
            existing = (
                db.query(StockPrice)
                .filter(StockPrice.company_id == company.id, StockPrice.date == price_date)
                .first()
            )
            if existing:
                continue

            price = StockPrice(
                company_id=company.id,
                date=price_date,
                open=_safe_float(row.get("Open")),
                high=_safe_float(row.get("High")),
                low=_safe_float(row.get("Low")),
                close=_safe_float(row.get("Close")),
                adj_close=_safe_float(row.get("Adj Close", row.get("Close"))),
                volume=_safe_int(row.get("Volume")),
            )
            db.add(price)
            count += 1

        db.flush()
        return count

    except Exception as e:
        logger.error(f"Error fetching prices for {company.symbol}: {e}")
        return 0


def fetch_and_store_fundamentals(db: Session, company: Company) -> int:
    """
    Fetch fundamental financial data from Yahoo Finance and store as FinancialMetric records.
    Uses the financials, balance_sheet, and cashflow properties of yfinance.
    Returns the number of records inserted.
    """
    try:
        ticker = yf.Ticker(company.symbol)
        info = ticker.info

        # Get annual financial statements
        income_stmt = ticker.financials  # Annual income statement
        balance_sheet = ticker.balance_sheet  # Annual balance sheet
        cashflow = ticker.cashflow  # Annual cash flow

        count = 0

        # Process each fiscal year available in income statement
        if income_stmt is not None and not income_stmt.empty:
            # Determine the most recent fiscal year (columns ordered newest-first)
            most_recent_fy = income_stmt.columns[0].year

            for col_date in income_stmt.columns:
                fiscal_year = col_date.year

                # Check if already exists
                existing = (
                    db.query(FinancialMetric)
                    .filter(
                        FinancialMetric.company_id == company.id,
                        FinancialMetric.fiscal_year == fiscal_year,
                        FinancialMetric.quarter == "FY",
                    )
                    .first()
                )
                if existing:
                    continue

                # Extract income statement items
                revenue = _safe_float(income_stmt.at["Total Revenue", col_date]) if "Total Revenue" in income_stmt.index else None
                net_profit = _safe_float(income_stmt.at["Net Income", col_date]) if "Net Income" in income_stmt.index else None
                operating_profit = _safe_float(income_stmt.at["Operating Income", col_date]) if "Operating Income" in income_stmt.index else (
                    _safe_float(income_stmt.at["EBIT", col_date]) if "EBIT" in income_stmt.index else None
                )

                # Extract balance sheet items
                total_assets = None
                total_equity = None
                total_debt_val = None
                if balance_sheet is not None and not balance_sheet.empty and col_date in balance_sheet.columns:
                    total_assets = _safe_float(balance_sheet.at["Total Assets", col_date]) if "Total Assets" in balance_sheet.index else None
                    total_equity = _safe_float(balance_sheet.at["Stockholders Equity", col_date]) if "Stockholders Equity" in balance_sheet.index else (
                        _safe_float(balance_sheet.at["Total Stockholder Equity", col_date]) if "Total Stockholder Equity" in balance_sheet.index else None
                    )
                    total_debt_val = _safe_float(balance_sheet.at["Total Debt", col_date]) if "Total Debt" in balance_sheet.index else (
                        _safe_float(balance_sheet.at["Long Term Debt", col_date]) if "Long Term Debt" in balance_sheet.index else None
                    )

                # Extract cash flow items
                ocf = None
                fcf = None
                if cashflow is not None and not cashflow.empty and col_date in cashflow.columns:
                    ocf = _safe_float(cashflow.at["Operating Cash Flow", col_date]) if "Operating Cash Flow" in cashflow.index else (
                        _safe_float(cashflow.at["Total Cash From Operating Activities", col_date]) if "Total Cash From Operating Activities" in cashflow.index else None
                    )
                    fcf = _safe_float(cashflow.at["Free Cash Flow", col_date]) if "Free Cash Flow" in cashflow.index else None

                # Compute ratios
                roce = None
                roe = None
                de_ratio = None

                if operating_profit and total_assets and total_debt_val is not None:
                    capital_employed = (total_assets - (total_debt_val if total_debt_val else 0))
                    if capital_employed and capital_employed > 0:
                        roce = round((operating_profit / capital_employed) * 100, 4)

                if net_profit and total_equity and total_equity > 0:
                    roe = round((net_profit / total_equity) * 100, 4)

                if total_debt_val is not None and total_equity and total_equity > 0:
                    de_ratio = round(total_debt_val / total_equity, 4)

                # IMPORTANT: Valuation ratios from info (PE, PB, EPS, yield, current ratio)
                # are TODAY's values – storing them for historical years would introduce
                # look-ahead bias. We only attach them to the MOST RECENT fiscal year.
                is_most_recent = (fiscal_year == most_recent_fy)

                pe_ratio = _safe_float(info.get("trailingPE")) if is_most_recent else None
                pb_ratio = _safe_float(info.get("priceToBook")) if is_most_recent else None
                eps = _safe_float(info.get("trailingEps")) if is_most_recent else None
                dividend_yield_val = None
                if is_most_recent:
                    dividend_yield_val = _safe_float(info.get("dividendYield"))
                    if dividend_yield_val:
                        dividend_yield_val = round(dividend_yield_val * 100, 4)  # Convert to %
                current_ratio_val = _safe_float(info.get("currentRatio")) if is_most_recent else None
                market_cap_val = _safe_float(info.get("marketCap")) if is_most_recent else None

                metric = FinancialMetric(
                    company_id=company.id,
                    fiscal_year=fiscal_year,
                    quarter="FY",
                    revenue=revenue,
                    net_profit=net_profit,
                    operating_profit=operating_profit,
                    total_assets=total_assets,
                    total_equity=total_equity,
                    total_debt=total_debt_val,
                    operating_cash_flow=ocf,
                    free_cash_flow=fcf,
                    roce=roce,
                    roe=roe,
                    pe_ratio=pe_ratio,
                    pb_ratio=pb_ratio,
                    dividend_yield=dividend_yield_val,
                    eps=eps,
                    debt_to_equity=de_ratio,
                    current_ratio=current_ratio_val,
                    market_cap=market_cap_val,
                )
                db.add(metric)
                count += 1

        db.flush()
        return count

    except Exception as e:
        logger.error(f"Error fetching fundamentals for {company.symbol}: {e}")
        return 0


def seed_all_data(
    db: Session,
    tickers: Optional[List[str]] = None,
    start_date: str = "2015-01-01",
    progress_callback=None,
) -> dict:
    """
    Main entry point to fetch and store all data for a list of tickers.
    Returns summary statistics.
    """
    if tickers is None:
        tickers = NIFTY_100_TICKERS

    stats = {
        "total_tickers": len(tickers),
        "successful": 0,
        "failed": 0,
        "prices_inserted": 0,
        "metrics_inserted": 0,
    }

    for i, symbol in enumerate(tickers):
        logger.info(f"Processing {symbol} ({i+1}/{len(tickers)})...")

        if progress_callback:
            progress_callback(symbol, i + 1, len(tickers))

        try:
            company = fetch_and_store_company(db, symbol)
            if company is None:
                stats["failed"] += 1
                continue

            prices_count = fetch_and_store_prices(db, company, start_date=start_date)
            metrics_count = fetch_and_store_fundamentals(db, company)

            db.commit()

            stats["successful"] += 1
            stats["prices_inserted"] += prices_count
            stats["metrics_inserted"] += metrics_count

            logger.info(f"  ✓ {symbol}: {prices_count} prices, {metrics_count} metrics")

            # Rate limiting to avoid Yahoo Finance throttling
            time.sleep(0.5)

        except Exception as e:
            db.rollback()
            logger.error(f"  ✗ {symbol}: {e}")
            stats["failed"] += 1

    return stats


def fetch_benchmark_data(
    db: Session,
    start_date: str = "2015-01-01",
    end_date: Optional[str] = None,
) -> pd.DataFrame:
    """
    Fetch Nifty 50 benchmark price data from Yahoo Finance.
    Returns a DataFrame with date and close columns.
    """
    if end_date is None:
        end_date = date.today().isoformat()

    try:
        nifty = yf.Ticker(NIFTY50_TICKER)
        df = nifty.history(start=start_date, end=end_date, auto_adjust=False)

        if df.empty:
            logger.warning("No Nifty 50 data available")
            return pd.DataFrame()

        df = df[["Close"]].copy()
        df.index = pd.to_datetime(df.index).date
        df.columns = ["close"]
        df.index.name = "date"
        return df.reset_index()

    except Exception as e:
        logger.error(f"Error fetching Nifty 50 data: {e}")
        return pd.DataFrame()
