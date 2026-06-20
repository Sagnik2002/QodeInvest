"""
Company model – stores metadata about listed Indian companies.
"""
from sqlalchemy import Column, Integer, String, BigInteger, DateTime, func
from sqlalchemy.orm import relationship
from app.database import Base


class Company(Base):
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    sector = Column(String(100), nullable=True)
    industry = Column(String(100), nullable=True)
    market_cap = Column(BigInteger, nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    prices = relationship("StockPrice", back_populates="company", cascade="all, delete-orphan")
    metrics = relationship("FinancialMetric", back_populates="company", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Company(symbol='{self.symbol}', name='{self.name}')>"
