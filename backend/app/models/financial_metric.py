"""
FinancialMetric model – stores fundamental data (P&L, Balance Sheet, ratios) per company per fiscal period.
"""
from sqlalchemy import Column, Integer, String, Numeric, ForeignKey, UniqueConstraint, Index
from sqlalchemy.orm import relationship
from app.database import Base


class FinancialMetric(Base):
    __tablename__ = "financial_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    fiscal_year = Column(Integer, nullable=False)
    quarter = Column(String(5), nullable=False, default="FY")  # "Q1","Q2","Q3","Q4","FY"

    # P&L items
    revenue = Column(Numeric(15, 2), nullable=True)
    net_profit = Column(Numeric(15, 2), nullable=True)  # PAT
    operating_profit = Column(Numeric(15, 2), nullable=True)

    # Balance Sheet items
    total_assets = Column(Numeric(15, 2), nullable=True)
    total_equity = Column(Numeric(15, 2), nullable=True)
    total_debt = Column(Numeric(15, 2), nullable=True)

    # Cash Flow items
    operating_cash_flow = Column(Numeric(15, 2), nullable=True)
    free_cash_flow = Column(Numeric(15, 2), nullable=True)

    # Performance & Valuation Ratios
    roce = Column(Numeric(8, 4), nullable=True)       # Return on Capital Employed %
    roe = Column(Numeric(8, 4), nullable=True)         # Return on Equity %
    pe_ratio = Column(Numeric(10, 4), nullable=True)   # Price to Earnings
    pb_ratio = Column(Numeric(10, 4), nullable=True)   # Price to Book
    dividend_yield = Column(Numeric(8, 4), nullable=True)
    eps = Column(Numeric(10, 2), nullable=True)        # Earnings per Share
    debt_to_equity = Column(Numeric(10, 4), nullable=True)
    current_ratio = Column(Numeric(10, 4), nullable=True)
    market_cap = Column(Numeric(18, 2), nullable=True)  # Market cap at time of reporting

    # Relationships
    company = relationship("Company", back_populates="metrics")

    # Constraints
    __table_args__ = (
        UniqueConstraint("company_id", "fiscal_year", "quarter", name="uq_metric_company_fy_q"),
        Index("idx_metrics_company_fy", "company_id", "fiscal_year"),
    )

    def __repr__(self):
        return f"<FinancialMetric(company_id={self.company_id}, fy={self.fiscal_year}, q='{self.quarter}')>"
