"""
Pydantic schemas for backtest request/response.
"""
from datetime import date
from typing import Optional, List, Literal
from pydantic import BaseModel, Field


class RankingMetric(BaseModel):
    """A single metric to rank stocks by."""
    metric: str = Field(..., description="Metric name: 'roe', 'roce', 'pe_ratio', 'pb_ratio', 'eps', 'dividend_yield', 'debt_to_equity', 'current_ratio', 'market_cap', 'net_profit', 'revenue'")
    order: Literal["asc", "desc"] = Field("desc", description="Sort order: 'asc' for ascending (lower is better), 'desc' for descending (higher is better)")


class FilterConfig(BaseModel):
    """Filters applied to the stock universe before ranking."""
    market_cap_min: Optional[float] = Field(None, description="Minimum market cap in Crores (INR)")
    market_cap_max: Optional[float] = Field(None, description="Maximum market cap in Crores (INR)")
    roce_min: Optional[float] = Field(None, description="Minimum ROCE (%)")
    pat_positive: bool = Field(False, description="Filter for PAT > 0")


class RankingConfig(BaseModel):
    """Ranking configuration for selecting top N stocks."""
    metrics: List[RankingMetric] = Field(
        default=[RankingMetric(metric="roe", order="desc")],
        description="List of metrics to rank by. Composite ranking averages individual ranks."
    )


class BacktestRequest(BaseModel):
    """Input parameters for running a backtest."""
    start_date: date = Field(..., description="Backtest start date")
    end_date: date = Field(..., description="Backtest end date")
    rebalance_frequency: Literal["monthly", "quarterly", "yearly"] = Field(
        "quarterly", description="How often to rebalance the portfolio"
    )
    portfolio_size: int = Field(20, ge=1, le=50, description="Number of stocks in portfolio")
    position_sizing: Literal["equal", "market_cap", "metric"] = Field(
        "equal", description="Position sizing method"
    )
    sizing_metric: Optional[str] = Field(
        None, description="Metric for metric-weighted sizing (e.g., 'roce'). Required when position_sizing='metric'."
    )
    initial_capital: float = Field(1000000, gt=0, description="Initial capital in INR")
    filters: FilterConfig = Field(default_factory=FilterConfig)
    ranking: RankingConfig = Field(default_factory=RankingConfig)
    compare_benchmark: bool = Field(True, description="Include Nifty 50 benchmark comparison")


class PortfolioEntry(BaseModel):
    """A single stock holding in a rebalance period."""
    symbol: str
    name: str
    weight: float
    entry_price: float
    exit_price: float
    returns_pct: float


class RebalanceLog(BaseModel):
    """Log of one rebalance period."""
    rebalance_date: str
    next_rebalance_date: str
    portfolio_value: float
    holdings: List[PortfolioEntry]


class PerformanceMetrics(BaseModel):
    """Aggregate performance metrics for the backtest."""
    cagr: float
    sharpe_ratio: float
    sortino_ratio: float
    max_drawdown: float
    volatility: float
    total_return: float
    win_rate: float
    best_month: float
    worst_month: float
    total_trades: int


class WinnerLoser(BaseModel):
    """A stock's performance summary."""
    symbol: str
    name: str
    total_return_pct: float
    appearances: int


class BacktestResponse(BaseModel):
    """Full backtest result returned to frontend."""
    equity_curve: List[dict]       # [{date, value, benchmark_value?}]
    drawdown_series: List[dict]    # [{date, drawdown}]
    metrics: PerformanceMetrics
    rebalance_logs: List[RebalanceLog]
    top_winners: List[WinnerLoser]
    top_losers: List[WinnerLoser]
    benchmark_metrics: Optional[PerformanceMetrics] = None


class PrebuiltStrategy(BaseModel):
    """A prebuilt strategy configuration."""
    name: str
    description: str
    config: BacktestRequest
