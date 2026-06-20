"""
Backtest Engine – Core backtesting logic for equity-based strategies.

Implements:
- User-defined date range and rebalancing frequency
- Filtering system (market cap, ROCE, PAT)
- Ranking system (single/multiple metrics with composite ranking)
- Position sizing (equal, market-cap, metric-weighted)
- No future data leakage (only uses data available before rebalance date)
- Equity curve, drawdown, and performance metrics computation
"""
import logging
from datetime import date, timedelta
from typing import List, Optional, Tuple
from dateutil.relativedelta import relativedelta

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import and_, func

from app.models.company import Company
from app.models.stock_price import StockPrice
from app.models.financial_metric import FinancialMetric
from app.schemas.backtest import (
    BacktestRequest,
    BacktestResponse,
    PerformanceMetrics,
    RebalanceLog,
    PortfolioEntry,
    WinnerLoser,
    FilterConfig,
    RankingConfig,
)
from app.services.data_collector import fetch_benchmark_data

logger = logging.getLogger(__name__)


def _generate_rebalance_dates(
    start_date: date, end_date: date, frequency: str
) -> List[date]:
    """Generate rebalance dates between start and end dates."""
    dates = []
    current = start_date

    delta_map = {
        "monthly": relativedelta(months=1),
        "quarterly": relativedelta(months=3),
        "yearly": relativedelta(years=1),
    }
    delta = delta_map.get(frequency, relativedelta(months=3))

    while current <= end_date:
        dates.append(current)
        current = current + delta

    # Ensure we include the end date as a final settlement
    if dates and dates[-1] < end_date:
        dates.append(end_date)

    return dates


def _get_nearest_trading_date(
    db: Session, target_date: date, direction: str = "forward"
) -> Optional[date]:
    """
    Find the nearest trading date to the target date.
    direction='forward' finds the next trading day on or after target_date.
    direction='backward' finds the most recent trading day on or before target_date.
    """
    if direction == "forward":
        result = (
            db.query(func.min(StockPrice.date))
            .filter(StockPrice.date >= target_date)
            .scalar()
        )
    else:
        result = (
            db.query(func.max(StockPrice.date))
            .filter(StockPrice.date <= target_date)
            .scalar()
        )
    return result


def _get_eligible_stocks(
    db: Session,
    rebalance_date: date,
    filters: FilterConfig,
) -> List[dict]:
    """
    Get stocks that pass all filters at the given rebalance date.
    CRITICAL: Only uses fundamental data from fiscal years BEFORE the rebalance year
    to prevent future data leakage.
    """
    # The latest fiscal year we can use is the year before the rebalance date.
    # This ensures no future data leakage - we only use publicly available data.
    max_fiscal_year = rebalance_date.year - 1

    # Subquery: get the most recent financial metric for each company
    # that was from a fiscal year before the rebalance date
    latest_metric_subq = (
        db.query(
            FinancialMetric.company_id,
            func.max(FinancialMetric.fiscal_year).label("max_fy"),
        )
        .filter(FinancialMetric.fiscal_year <= max_fiscal_year)
        .filter(FinancialMetric.quarter == "FY")
        .group_by(FinancialMetric.company_id)
        .subquery()
    )

    # Join to get the actual metric records
    query = (
        db.query(Company, FinancialMetric)
        .join(FinancialMetric, Company.id == FinancialMetric.company_id)
        .join(
            latest_metric_subq,
            and_(
                FinancialMetric.company_id == latest_metric_subq.c.company_id,
                FinancialMetric.fiscal_year == latest_metric_subq.c.max_fy,
            ),
        )
        .filter(FinancialMetric.quarter == "FY")
    )

    # Apply filters
    # Market cap: stored as absolute INR value; UI sends Crores → multiply by 1 Cr = 10_000_000
    CRORE = 1e7
    if filters.market_cap_min is not None:
        min_cap = filters.market_cap_min * CRORE
        # Use the best available market cap: metric-level first, fallback to company-level.
        # Both must satisfy the minimum – NULL values fail the check (no data = excluded).
        query = query.filter(
            func.coalesce(FinancialMetric.market_cap, Company.market_cap) >= min_cap
        )

    if filters.market_cap_max is not None:
        max_cap = filters.market_cap_max * CRORE
        # Coalesce so that a company with NULL metric market_cap uses Company.market_cap.
        # If both are NULL, coalesce returns NULL which fails the <= comparison, correctly
        # excluding the company when we don't know its size.
        query = query.filter(
            func.coalesce(FinancialMetric.market_cap, Company.market_cap) <= max_cap
        )

    if filters.roce_min is not None:
        query = query.filter(FinancialMetric.roce >= filters.roce_min)

    if filters.pat_positive:
        query = query.filter(FinancialMetric.net_profit > 0)

    results = query.all()

    stocks = []
    for company, metric in results:
        # Verify the stock has price data around the rebalance date
        has_price = (
            db.query(StockPrice)
            .filter(
                StockPrice.company_id == company.id,
                StockPrice.date <= rebalance_date,
                StockPrice.date >= rebalance_date - timedelta(days=10),
            )
            .first()
        )
        if not has_price:
            continue

        stocks.append({
            "company_id": company.id,
            "symbol": company.symbol,
            "name": company.name,
            "market_cap": float(metric.market_cap or company.market_cap or 0),
            "roce": float(metric.roce or 0),
            "roe": float(metric.roe or 0),
            "pe_ratio": float(metric.pe_ratio or 0),
            "pb_ratio": float(metric.pb_ratio or 0),
            "eps": float(metric.eps or 0),
            "dividend_yield": float(metric.dividend_yield or 0),
            "debt_to_equity": float(metric.debt_to_equity or 0),
            "current_ratio": float(metric.current_ratio or 0),
            "net_profit": float(metric.net_profit or 0),
            "revenue": float(metric.revenue or 0),
        })

    return stocks


def _rank_stocks(
    stocks: List[dict],
    ranking: RankingConfig,
    portfolio_size: int,
) -> List[dict]:
    """
    Rank stocks based on one or more metrics. For composite ranking,
    average individual ranks and select the top N.
    """
    if not stocks:
        return []

    df = pd.DataFrame(stocks)

    # Allowed ranking metrics (must match keys produced by _get_eligible_stocks)
    ALLOWED_METRICS = {
        "roe", "roce", "pe_ratio", "pb_ratio", "eps", "dividend_yield",
        "debt_to_equity", "current_ratio", "market_cap", "net_profit", "revenue",
    }

    # Compute individual ranks for each metric
    rank_columns = []
    for rm in ranking.metrics:
        metric_name = rm.metric
        if metric_name not in ALLOWED_METRICS:
            logger.warning(f"Ranking metric '{metric_name}' is not recognised; skipping.")
            continue
        if metric_name not in df.columns:
            logger.warning(f"Ranking metric '{metric_name}' not found in eligible stocks; skipping.")
            continue

        ascending = rm.order == "asc"  # asc = lower is better (gets rank 1)
        rank_col = f"rank_{metric_name}"
        df[rank_col] = df[metric_name].rank(ascending=ascending, method="min", na_option="bottom")
        rank_columns.append(rank_col)

    if not rank_columns:
        # No valid ranking metrics, just take first N
        return stocks[:portfolio_size]

    # Composite rank: average of all individual ranks
    df["composite_rank"] = df[rank_columns].mean(axis=1)
    df = df.sort_values("composite_rank").head(portfolio_size)

    return df.to_dict("records")


def _compute_weights(
    selected_stocks: List[dict],
    position_sizing: str,
    sizing_metric: Optional[str] = None,
) -> List[Tuple[dict, float]]:
    """
    Compute portfolio weights based on the position sizing method.
    Returns list of (stock, weight) tuples.
    """
    n = len(selected_stocks)
    if n == 0:
        return []

    if position_sizing == "equal":
        weight = 1.0 / n
        return [(s, weight) for s in selected_stocks]

    elif position_sizing == "market_cap":
        total_mcap = sum(s.get("market_cap", 0) for s in selected_stocks)
        if total_mcap <= 0:
            weight = 1.0 / n
            return [(s, weight) for s in selected_stocks]
        return [(s, s.get("market_cap", 0) / total_mcap) for s in selected_stocks]

    elif position_sizing == "metric":
        metric_key = sizing_metric or "roce"
        values = [abs(s.get(metric_key, 0)) for s in selected_stocks]
        total = sum(values)
        if total <= 0:
            weight = 1.0 / n
            return [(s, weight) for s in selected_stocks]
        return [(s, abs(s.get(metric_key, 0)) / total) for s in selected_stocks]

    else:
        weight = 1.0 / n
        return [(s, weight) for s in selected_stocks]


def _get_stock_price_on_date(
    db: Session, company_id: int, target_date: date
) -> Optional[float]:
    """Get the closing price for a stock on or just before the target date."""
    price = (
        db.query(StockPrice.close)
        .filter(
            StockPrice.company_id == company_id,
            StockPrice.date <= target_date,
        )
        .order_by(StockPrice.date.desc())
        .first()
    )
    return float(price[0]) if price else None


def _get_daily_prices(
    db: Session, company_id: int, start_date: date, end_date: date
) -> pd.DataFrame:
    """Get daily closing prices for a stock between two dates."""
    prices = (
        db.query(StockPrice.date, StockPrice.close)
        .filter(
            StockPrice.company_id == company_id,
            StockPrice.date >= start_date,
            StockPrice.date <= end_date,
        )
        .order_by(StockPrice.date)
        .all()
    )
    if not prices:
        return pd.DataFrame(columns=["date", "close"])

    df = pd.DataFrame(prices, columns=["date", "close"])
    df["close"] = df["close"].astype(float)
    return df


def _compute_performance_metrics(
    equity_curve: pd.DataFrame, risk_free_rate: float = 0.06
) -> PerformanceMetrics:
    """
    Compute performance metrics from an equity curve DataFrame.
    equity_curve must have columns: 'date', 'value'
    """
    if equity_curve.empty or len(equity_curve) < 2:
        return PerformanceMetrics(
            cagr=0, sharpe_ratio=0, sortino_ratio=0, max_drawdown=0,
            volatility=0, total_return=0, win_rate=0, best_month=0,
            worst_month=0, total_trades=0,
        )

    values = equity_curve["value"].values
    dates = pd.to_datetime(equity_curve["date"])

    # Total return
    total_return = (values[-1] / values[0] - 1) * 100

    # CAGR
    years = (dates.iloc[-1] - dates.iloc[0]).days / 365.25
    if years > 0 and values[0] > 0:
        cagr = ((values[-1] / values[0]) ** (1 / years) - 1) * 100
    else:
        cagr = 0

    # Daily returns
    daily_returns = pd.Series(values).pct_change().dropna()

    # Volatility (annualized)
    volatility = daily_returns.std() * np.sqrt(252) * 100 if len(daily_returns) > 1 else 0

    # Sharpe Ratio (annualized)
    if volatility > 0:
        daily_rf = risk_free_rate / 252
        excess_returns = daily_returns - daily_rf
        sharpe = (excess_returns.mean() / excess_returns.std()) * np.sqrt(252)
    else:
        sharpe = 0

    # Sortino Ratio
    downside_returns = daily_returns[daily_returns < 0]
    if len(downside_returns) > 0:
        downside_std = downside_returns.std() * np.sqrt(252)
        if downside_std > 0:
            sortino = ((daily_returns.mean() * 252 - risk_free_rate) / downside_std)
        else:
            sortino = 0
    else:
        sortino = 0

    # Max Drawdown
    cumulative = pd.Series(values)
    running_max = cumulative.cummax()
    drawdowns = (cumulative - running_max) / running_max
    max_drawdown = abs(drawdowns.min()) * 100

    # Monthly returns for win rate, best/worst month
    equity_curve_copy = equity_curve.copy()
    equity_curve_copy["date"] = pd.to_datetime(equity_curve_copy["date"])
    equity_curve_copy = equity_curve_copy.set_index("date")
    monthly = equity_curve_copy["value"].resample("ME").last().pct_change().dropna()

    win_rate = (len(monthly[monthly > 0]) / len(monthly) * 100) if len(monthly) > 0 else 0
    best_month = monthly.max() * 100 if len(monthly) > 0 else 0
    worst_month = monthly.min() * 100 if len(monthly) > 0 else 0

    return PerformanceMetrics(
        cagr=round(cagr, 2),
        sharpe_ratio=round(sharpe, 2),
        sortino_ratio=round(sortino, 2),
        max_drawdown=round(max_drawdown, 2),
        volatility=round(volatility, 2),
        total_return=round(total_return, 2),
        win_rate=round(win_rate, 2),
        best_month=round(best_month, 2),
        worst_month=round(worst_month, 2),
        total_trades=0,  # Will be set by caller
    )


def run_backtest(db: Session, request: BacktestRequest) -> BacktestResponse:
    """
    Execute a full backtest based on the provided parameters.
    This is the main entry point for the backtest engine.
    """
    logger.info(f"Starting backtest: {request.start_date} to {request.end_date}")

    # Generate rebalance dates
    rebalance_dates = _generate_rebalance_dates(
        request.start_date, request.end_date, request.rebalance_frequency
    )

    if len(rebalance_dates) < 2:
        raise ValueError("Date range too short for the selected rebalance frequency")

    # Snap rebalance dates to nearest trading days
    trading_rebalance_dates = []
    for rd in rebalance_dates:
        td = _get_nearest_trading_date(db, rd, "forward")
        if td and td <= request.end_date:
            trading_rebalance_dates.append(td)

    if len(trading_rebalance_dates) < 2:
        raise ValueError("Not enough trading days in the given date range")

    # Initialize portfolio tracking
    capital = request.initial_capital
    all_equity_points = []
    all_rebalance_logs = []
    stock_performance = {}  # symbol -> cumulative return tracking
    total_trades = 0

    # Process each rebalance period
    for period_idx in range(len(trading_rebalance_dates) - 1):
        rebal_date = trading_rebalance_dates[period_idx]
        next_rebal_date = trading_rebalance_dates[period_idx + 1]

        logger.info(f"Rebalance period {period_idx + 1}: {rebal_date} to {next_rebal_date}")

        # Step 1: Get eligible stocks (with no future leakage)
        eligible_stocks = _get_eligible_stocks(db, rebal_date, request.filters)

        if not eligible_stocks:
            logger.warning(f"No eligible stocks on {rebal_date}, holding cash")
            # Add flat equity curve for this period
            all_equity_points.append({"date": rebal_date.isoformat(), "value": capital})
            all_equity_points.append({"date": next_rebal_date.isoformat(), "value": capital})
            continue

        # Step 2: Rank and select top N
        selected_stocks = _rank_stocks(
            eligible_stocks, request.ranking, request.portfolio_size
        )

        # Step 3: Compute weights
        weighted_stocks = _compute_weights(
            selected_stocks, request.position_sizing, request.sizing_metric
        )

        # Step 4: Build portfolio for this period
        holdings = []
        period_daily_values = {}  # date -> total portfolio value

        for stock, weight in weighted_stocks:
            company_id = stock["company_id"]
            allocated_capital = capital * weight

            # Get entry price
            entry_price = _get_stock_price_on_date(db, company_id, rebal_date)
            if entry_price is None or entry_price <= 0:
                continue

            shares = allocated_capital / entry_price

            # Get daily prices for this period
            daily_prices = _get_daily_prices(db, company_id, rebal_date, next_rebal_date)

            for _, row in daily_prices.iterrows():
                d = row["date"].isoformat() if hasattr(row["date"], "isoformat") else str(row["date"])
                if d not in period_daily_values:
                    period_daily_values[d] = 0
                period_daily_values[d] += shares * row["close"]

            # Get exit price
            exit_price = _get_stock_price_on_date(db, company_id, next_rebal_date)
            if exit_price is None:
                exit_price = entry_price

            returns_pct = ((exit_price / entry_price) - 1) * 100

            holdings.append(PortfolioEntry(
                symbol=stock["symbol"],
                name=stock["name"],
                weight=round(weight * 100, 2),
                entry_price=round(entry_price, 2),
                exit_price=round(exit_price, 2),
                returns_pct=round(returns_pct, 2),
            ))

            # Track cumulative performance per stock
            sym = stock["symbol"]
            if sym not in stock_performance:
                stock_performance[sym] = {"name": stock["name"], "total_return": 1.0, "appearances": 0}
            stock_performance[sym]["total_return"] *= (1 + returns_pct / 100)
            stock_performance[sym]["appearances"] += 1
            total_trades += 1

        # Build equity curve for this period
        if period_daily_values:
            sorted_dates = sorted(period_daily_values.keys())
            for d in sorted_dates:
                all_equity_points.append({"date": d, "value": round(period_daily_values[d], 2)})

            # Update capital for next period (use last tracked daily value)
            capital = period_daily_values[sorted_dates[-1]]
        else:
            # No daily price data available for this period (e.g. no stocks had price data).
            # Fall back to computing end-of-period capital from entry/exit prices in holdings.
            if holdings:
                period_gain = sum(
                    (h.exit_price / h.entry_price) * (h.weight / 100) * capital
                    for h in holdings
                    if h.entry_price > 0
                )
                capital = period_gain if period_gain > 0 else capital
            # Always emit at least start/end points so equity curve is continuous
            all_equity_points.append({"date": rebal_date.isoformat(), "value": round(capital, 2)})
            all_equity_points.append({"date": next_rebal_date.isoformat(), "value": round(capital, 2)})

        # Create rebalance log
        all_rebalance_logs.append(RebalanceLog(
            rebalance_date=rebal_date.isoformat(),
            next_rebalance_date=next_rebal_date.isoformat(),
            portfolio_value=round(capital, 2),
            holdings=holdings,
        ))

    # Deduplicate and sort equity curve
    seen_dates = set()
    unique_equity = []
    for point in all_equity_points:
        if point["date"] not in seen_dates:
            seen_dates.add(point["date"])
            unique_equity.append(point)
    unique_equity.sort(key=lambda x: x["date"])

    # Compute drawdown series
    if unique_equity:
        values = [p["value"] for p in unique_equity]
        running_max = pd.Series(values).cummax()
        drawdown_series = [
            {
                "date": unique_equity[i]["date"],
                "drawdown": round(((values[i] - running_max.iloc[i]) / running_max.iloc[i]) * 100, 2),
            }
            for i in range(len(values))
        ]
    else:
        drawdown_series = []

    # Compute performance metrics
    equity_df = pd.DataFrame(unique_equity)
    metrics = _compute_performance_metrics(equity_df)
    metrics.total_trades = total_trades

    # Top winners and losers
    performance_list = [
        {
            "symbol": sym,
            "name": data["name"],
            "total_return_pct": round((data["total_return"] - 1) * 100, 2),
            "appearances": data["appearances"],
        }
        for sym, data in stock_performance.items()
    ]
    performance_list.sort(key=lambda x: x["total_return_pct"], reverse=True)

    top_winners = [WinnerLoser(**p) for p in performance_list[:10]]
    top_losers = [WinnerLoser(**p) for p in performance_list[-10:]][::-1]

    # Benchmark comparison
    benchmark_metrics = None
    if request.compare_benchmark:
        try:
            bench_df = fetch_benchmark_data(
                db,
                start_date=request.start_date.isoformat(),
                end_date=request.end_date.isoformat(),
            )
            if not bench_df.empty:
                # Normalize benchmark to start at initial capital
                initial_bench = bench_df["close"].iloc[0]
                bench_df["value"] = bench_df["close"] / initial_bench * request.initial_capital
                bench_df["date"] = bench_df["date"].astype(str)
                benchmark_metrics = _compute_performance_metrics(
                    bench_df[["date", "value"]]
                )

                # Add benchmark values to equity curve
                bench_dict = dict(zip(bench_df["date"].astype(str), bench_df["value"]))
                for point in unique_equity:
                    point["benchmark_value"] = round(bench_dict.get(point["date"], 0), 2)

        except Exception as e:
            logger.error(f"Error computing benchmark: {e}")

    return BacktestResponse(
        equity_curve=unique_equity,
        drawdown_series=drawdown_series,
        metrics=metrics,
        rebalance_logs=all_rebalance_logs,
        top_winners=top_winners,
        top_losers=top_losers,
        benchmark_metrics=benchmark_metrics,
    )


# Prebuilt strategies
PREBUILT_STRATEGIES = {
    "value": {
        "name": "Value Strategy",
        "description": "Selects stocks with low PE ratio, high ROCE, and positive PAT. Equal-weighted portfolio of top 20 stocks rebalanced quarterly.",
        "config": {
            "rebalance_frequency": "quarterly",
            "portfolio_size": 20,
            "position_sizing": "equal",
            "filters": {
                "roce_min": 10,
                "pat_positive": True,
            },
            "ranking": {
                "metrics": [
                    {"metric": "pe_ratio", "order": "asc"},
                    {"metric": "roce", "order": "desc"},
                ]
            },
            "compare_benchmark": True,
        },
    },
    "quality": {
        "name": "Quality Strategy",
        "description": "Focuses on high ROE, low debt-to-equity companies. Market-cap weighted portfolio of top 15 stocks rebalanced quarterly.",
        "config": {
            "rebalance_frequency": "quarterly",
            "portfolio_size": 15,
            "position_sizing": "market_cap",
            "filters": {
                "pat_positive": True,
            },
            "ranking": {
                "metrics": [
                    {"metric": "roe", "order": "desc"},
                    {"metric": "debt_to_equity", "order": "asc"},
                ]
            },
            "compare_benchmark": True,
        },
    },
    "momentum": {
        "name": "Momentum Strategy",
        "description": "Selects large-cap stocks with highest EPS growth. Equal-weighted portfolio of top 20 stocks rebalanced monthly.",
        "config": {
            "rebalance_frequency": "monthly",
            "portfolio_size": 20,
            "position_sizing": "equal",
            "filters": {
                "market_cap_min": 5000,
                "pat_positive": True,
            },
            "ranking": {
                "metrics": [
                    {"metric": "eps", "order": "desc"},
                ]
            },
            "compare_benchmark": True,
        },
    },
}
