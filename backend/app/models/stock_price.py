"""
StockPrice model – stores daily OHLCV data for each company.
"""
from sqlalchemy import Column, Integer, Date, Numeric, BigInteger, ForeignKey, UniqueConstraint, Index
from sqlalchemy.orm import relationship
from app.database import Base


class StockPrice(Base):
    __tablename__ = "stock_prices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    date = Column(Date, nullable=False)
    open = Column(Numeric(12, 2), nullable=True)
    high = Column(Numeric(12, 2), nullable=True)
    low = Column(Numeric(12, 2), nullable=True)
    close = Column(Numeric(12, 2), nullable=False)
    adj_close = Column(Numeric(12, 2), nullable=True)
    volume = Column(BigInteger, nullable=True)

    # Relationships
    company = relationship("Company", back_populates="prices")

    # Constraints
    __table_args__ = (
        UniqueConstraint("company_id", "date", name="uq_price_company_date"),
        Index("idx_prices_company_date", "company_id", "date"),
    )

    def __repr__(self):
        return f"<StockPrice(company_id={self.company_id}, date='{self.date}', close={self.close})>"
