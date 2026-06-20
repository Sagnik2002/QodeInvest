# Qode Backtesting Platform

End-to-end backtesting platform for equity-based strategies on Indian stocks. Built with **FastAPI** (Python), **PostgreSQL**, and **Next.js** (React + TailwindCSS).

![Architecture](https://img.shields.io/badge/Backend-FastAPI-009688?style=flat-square&logo=fastapi)
![Database](https://img.shields.io/badge/Database-PostgreSQL-4169E1?style=flat-square&logo=postgresql)
![Frontend](https://img.shields.io/badge/Frontend-Next.js-000000?style=flat-square&logo=nextdotjs)
![Data](https://img.shields.io/badge/Data-Yahoo_Finance-7B1FA2?style=flat-square)

---

## 🏗️ Architecture Overview

```
┌─────────────────────────────────┐
│  Frontend (Next.js + Tailwind)  │
│  ├─ BacktestForm                │
│  ├─ EquityCurve (Recharts)      │
│  ├─ DrawdownChart               │
│  ├─ MetricsCards                │
│  ├─ WinnersLosers               │
│  ├─ PortfolioLogs               │
│  └─ ExportButton (CSV/Excel)    │
└──────────────┬──────────────────┘
               │ REST API
┌──────────────▼──────────────────┐
│  Backend (FastAPI + Python)     │
│  ├─ /api/backtest/run           │
│  ├─ /api/backtest/prebuilt      │
│  ├─ /api/backtest/compare       │
│  ├─ /api/backtest/export/csv    │
│  ├─ /api/backtest/export/excel  │
│  ├─ /api/data/seed              │
│  └─ /api/data/companies         │
│                                 │
│  Services:                      │
│  ├─ BacktestEngine              │
│  └─ DataCollector (yfinance)    │
└──────────────┬──────────────────┘
               │ SQLAlchemy ORM
┌──────────────▼──────────────────┐
│  PostgreSQL Database            │
│  ├─ companies (100+ stocks)     │
│  ├─ stock_prices (OHLCV)        │
│  └─ financial_metrics (ratios)  │
└─────────────────────────────────┘
```

---

## 📁 Directory Structure

```
QodeInvest/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI entry point
│   │   ├── config.py               # Environment configuration
│   │   ├── database.py             # SQLAlchemy setup
│   │   ├── models/                 # ORM models
│   │   │   ├── company.py          # Company metadata
│   │   │   ├── stock_price.py      # Daily OHLCV data
│   │   │   └── financial_metric.py # Fundamental data + ratios
│   │   ├── schemas/
│   │   │   └── backtest.py         # Pydantic request/response schemas
│   │   ├── services/
│   │   │   ├── data_collector.py   # Yahoo Finance data fetcher
│   │   │   └── backtest_engine.py  # Core backtesting logic
│   │   └── routers/
│   │       ├── backtest.py         # Backtest API endpoints
│   │       └── data.py             # Data management endpoints
│   ├── seed_data.py                # CLI script to seed database
│   ├── requirements.txt
│   └── .env
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   │   ├── layout.tsx          # Root layout with SEO
│   │   │   ├── page.tsx            # Main application page
│   │   │   └── globals.css         # Design system & styles
│   │   ├── components/
│   │   │   ├── BacktestForm.tsx    # Strategy configuration form
│   │   │   ├── EquityCurve.tsx     # Equity curve line chart
│   │   │   ├── DrawdownChart.tsx   # Drawdown area chart
│   │   │   ├── MetricsCards.tsx    # Performance metrics grid
│   │   │   ├── WinnersLosers.tsx   # Top winners/losers tables
│   │   │   ├── PortfolioLogs.tsx   # Rebalance period logs
│   │   │   └── ExportButton.tsx    # CSV/Excel export
│   │   ├── lib/
│   │   │   └── api.ts              # Type-safe API client
│   │   └── types/
│   │       └── backtest.ts         # TypeScript type definitions
│   ├── .env.local
│   └── package.json
└── README.md
```

---

## 🚀 Setup & Running

### Prerequisites

- **Python 3.10+**
- **Node.js 18+**
- **PostgreSQL 14+** (running locally on port 5432)

### 1. Database Setup

```bash
# Create the PostgreSQL database
psql -U postgres -c "CREATE DATABASE qode_backtest;"
```

### 2. Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS/Linux

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your PostgreSQL credentials if needed

# Start the API server (tables are auto-created on startup)
uvicorn app.main:app --reload --port 8000
```

### 3. Seed Data

```bash
# In another terminal, with venv activated:
cd backend

# Quick seed (10 stocks, ~2 minutes)
python seed_data.py --quick

# Full seed (100+ stocks, ~15 minutes)
python seed_data.py

# Or seed via API (from the frontend or curl):
# POST http://localhost:8000/api/data/seed?limit=10
```

### 4. Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
```

### 5. Open the App

Navigate to **http://localhost:3000** in your browser.

---

## ⚙️ Features

### Backtest Engine
- **Date range**: User-defined start and end dates
- **Rebalancing**: Monthly, quarterly, or yearly
- **Portfolio size**: Top N stocks (1-50)
- **Position sizing**: Equal-weighted, market-cap weighted, or metric-weighted
- **Filtering system**: Market cap range, ROCE threshold, PAT positivity
- **Ranking system**: Single or composite ranking by multiple metrics
- **No future data leakage**: Only uses data published before each rebalance date
- **Compounding**: Tracks portfolio value across rebalance periods

### Data Collection
- **100+ NSE-listed companies** (Nifty 100 components)
- **OHLCV price data** from Yahoo Finance (2015-present)
- **Fundamental data**: Revenue, PAT, ROE, ROCE, P/E, P/B, D/E, EPS, etc.
- Computed from financial statements (Income, Balance Sheet, Cash Flow)

### Frontend
- **Equity curve** with Nifty 50 benchmark overlay
- **Drawdown chart** with gradient visualization
- **Performance metrics**: CAGR, Sharpe, Sortino, Max Drawdown, Volatility, Win Rate
- **Top winners & losers** across all rebalance periods
- **Portfolio rebalance logs** with expandable per-period details
- **Export**: CSV and Excel (multi-sheet) download
- **Prebuilt strategies**: Value, Quality, Momentum
- **Dark mode** with glassmorphism design

### Bonus Features
- ✅ API endpoints via FastAPI (with Swagger docs at `/docs`)
- ✅ Prebuilt strategies (Value, Quality, Momentum)
- ✅ Strategy comparison endpoint
- ✅ Nifty 50 benchmark comparison

---

## 📊 API Documentation

Once the backend is running, visit **http://localhost:8000/docs** for the interactive Swagger UI.

### Key Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/backtest/run` | Run a backtest |
| GET | `/api/backtest/prebuilt` | List prebuilt strategies |
| POST | `/api/backtest/compare` | Compare multiple strategies |
| POST | `/api/backtest/export/csv` | Export results as CSV |
| POST | `/api/backtest/export/excel` | Export results as Excel |
| GET | `/api/data/seed-status` | Check database status |
| POST | `/api/data/seed` | Trigger data collection |
| GET | `/api/data/companies` | List all companies |

---

## 🗄️ Database Schema

### `companies`
Stores metadata about listed Indian companies (symbol, name, sector, market cap).

### `stock_prices`
Daily OHLCV data indexed by `(company_id, date)` with unique constraint.

### `financial_metrics`
Annual fundamental data per company: P&L items, balance sheet items, cash flow items, and computed ratios (ROCE, ROE, P/E, P/B, D/E, EPS, etc.).

---

## 🔧 Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python, FastAPI, SQLAlchemy, Pandas, NumPy |
| Database | PostgreSQL |
| Data Source | Yahoo Finance (yfinance) |
| Frontend | Next.js 15, React, TypeScript |
| Styling | TailwindCSS v4 |
| Charts | Recharts |
| Icons | Lucide React |
| Export | openpyxl (Excel), pandas (CSV) |

---

## 📝 Assumptions

1. **Data freshness**: Price data is fetched once and cached in the database. Re-run `seed_data.py` to update.
2. **Fiscal year mapping**: For Indian companies, fiscal year ending March is mapped to the previous calendar year to prevent future leakage.
3. **Rebalance execution**: Trades are assumed to execute at the closing price on the rebalance date.
4. **Transaction costs**: Not included in the current version (can be added as a parameter).
5. **Corporate actions**: Adjusted close prices from Yahoo Finance account for splits and dividends.

---

## 📄 License

This project was built as part of the Qode Investment Advisors Full Stack Developer Assignment.
