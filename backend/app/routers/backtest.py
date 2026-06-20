"""
Backtest API Router – Endpoints for running backtests and retrieving prebuilt strategies.
"""
import io
import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
import pandas as pd

from app.database import get_db
from app.schemas.backtest import BacktestRequest, BacktestResponse, PrebuiltStrategy
from app.services.backtest_engine import run_backtest, PREBUILT_STRATEGIES

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/backtest", tags=["backtest"])


@router.post("/run", response_model=BacktestResponse)
def run_backtest_endpoint(request: BacktestRequest, db: Session = Depends(get_db)):
    """
    Run a backtest with the provided configuration.
    Returns equity curve, drawdown, performance metrics, and portfolio logs.
    """
    try:
        # Validate dates
        if request.start_date >= request.end_date:
            raise HTTPException(status_code=400, detail="start_date must be before end_date")

        if request.end_date > date.today():
            raise HTTPException(status_code=400, detail="end_date cannot be in the future")

        if request.position_sizing == "metric" and not request.sizing_metric:
            raise HTTPException(
                status_code=400,
                detail="sizing_metric is required when position_sizing is 'metric'",
            )

        result = run_backtest(db, request)
        return result

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Backtest failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Backtest failed: {str(e)}")


@router.get("/prebuilt", response_model=list[PrebuiltStrategy])
def get_prebuilt_strategies():
    """Get list of available prebuilt strategies."""
    # Use dynamic dates: last 6 years up to end of the previous calendar year
    today = date.today()
    default_end = date(today.year - 1, 12, 31)
    default_start = date(today.year - 7, 1, 1)

    strategies = []
    for key, data in PREBUILT_STRATEGIES.items():
        strategies.append(PrebuiltStrategy(
            name=data["name"],
            description=data["description"],
            config=BacktestRequest(
                start_date=default_start,
                end_date=default_end,
                initial_capital=1000000,
                **data["config"],
            ),
        ))
    return strategies


@router.post("/compare")
def compare_strategies(
    strategies: list[BacktestRequest],
    db: Session = Depends(get_db),
):
    """
    Run multiple backtests and return results for comparison.
    """
    if len(strategies) > 5:
        raise HTTPException(status_code=400, detail="Maximum 5 strategies for comparison")

    results = []
    for i, strategy in enumerate(strategies):
        try:
            result = run_backtest(db, strategy)
            results.append({
                "strategy_index": i,
                "metrics": result.metrics.model_dump(),
                "equity_curve": result.equity_curve,
            })
        except Exception as e:
            results.append({
                "strategy_index": i,
                "error": str(e),
            })

    return results


@router.post("/export/csv")
def export_csv(request: BacktestRequest, db: Session = Depends(get_db)):
    """Run a backtest and export results as CSV."""
    try:
        result = run_backtest(db, request)

        # Build CSV data
        rows = []
        for log in result.rebalance_logs:
            for holding in log.holdings:
                rows.append({
                    "Rebalance Date": log.rebalance_date,
                    "Next Rebalance": log.next_rebalance_date,
                    "Portfolio Value": log.portfolio_value,
                    "Symbol": holding.symbol,
                    "Name": holding.name,
                    "Weight (%)": holding.weight,
                    "Entry Price": holding.entry_price,
                    "Exit Price": holding.exit_price,
                    "Return (%)": holding.returns_pct,
                })

        df = pd.DataFrame(rows)
        buffer = io.StringIO()
        df.to_csv(buffer, index=False)
        buffer.seek(0)

        return StreamingResponse(
            io.BytesIO(buffer.getvalue().encode()),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=backtest_results.csv"},
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/export/excel")
def export_excel(request: BacktestRequest, db: Session = Depends(get_db)):
    """Run a backtest and export results as Excel."""
    try:
        result = run_backtest(db, request)

        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            # Portfolio Logs sheet
            rows = []
            for log in result.rebalance_logs:
                for holding in log.holdings:
                    rows.append({
                        "Rebalance Date": log.rebalance_date,
                        "Next Rebalance": log.next_rebalance_date,
                        "Portfolio Value": log.portfolio_value,
                        "Symbol": holding.symbol,
                        "Name": holding.name,
                        "Weight (%)": holding.weight,
                        "Entry Price": holding.entry_price,
                        "Exit Price": holding.exit_price,
                        "Return (%)": holding.returns_pct,
                    })
            pd.DataFrame(rows).to_excel(writer, sheet_name="Portfolio Logs", index=False)

            # Equity Curve sheet
            pd.DataFrame(result.equity_curve).to_excel(writer, sheet_name="Equity Curve", index=False)

            # Performance Metrics sheet
            metrics_dict = result.metrics.model_dump()
            pd.DataFrame([metrics_dict]).to_excel(writer, sheet_name="Metrics", index=False)

            # Winners & Losers sheet
            winners = [w.model_dump() for w in result.top_winners]
            losers = [l.model_dump() for l in result.top_losers]
            pd.DataFrame(winners).to_excel(writer, sheet_name="Top Winners", index=False)
            pd.DataFrame(losers).to_excel(writer, sheet_name="Top Losers", index=False)

        buffer.seek(0)

        return StreamingResponse(
            buffer,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=backtest_results.xlsx"},
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
