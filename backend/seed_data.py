"""
Seed Data Script – Standalone script to fetch and populate the database
with stock data from Yahoo Finance.

Usage:
    python seed_data.py              # Seed all 100+ stocks
    python seed_data.py --limit 30   # Seed only first 30 stocks
    python seed_data.py --quick      # Seed 10 stocks for quick testing
"""
import argparse
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Seed database with stock data")
    parser.add_argument("--limit", type=int, help="Limit number of stocks to fetch")
    parser.add_argument("--quick", action="store_true", help="Quick mode: seed 10 stocks")
    parser.add_argument("--start-date", default="2015-01-01", help="Start date for price data")
    args = parser.parse_args()

    # Import after arg parsing to avoid slow imports when just checking --help
    from app.database import engine, Base, SessionLocal
    from app.services.data_collector import seed_all_data, NIFTY_100_TICKERS

    # Create tables
    logger.info("Creating database tables...")
    Base.metadata.create_all(bind=engine)

    # Determine ticker list
    limit = args.limit
    if args.quick:
        limit = 10

    tickers = NIFTY_100_TICKERS[:limit] if limit else NIFTY_100_TICKERS

    logger.info(f"Seeding data for {len(tickers)} stocks...")
    logger.info(f"Price data start date: {args.start_date}")

    db = SessionLocal()
    try:
        def progress(symbol, index, total):
            pct = (index / total) * 100
            logger.info(f"[{pct:.0f}%] Processing {symbol} ({index}/{total})")

        stats = seed_all_data(
            db,
            tickers=tickers,
            start_date=args.start_date,
            progress_callback=progress,
        )

        logger.info("=" * 50)
        logger.info("Seeding Complete!")
        logger.info(f"  Successful: {stats['successful']}/{stats['total_tickers']}")
        logger.info(f"  Failed: {stats['failed']}")
        logger.info(f"  Price records inserted: {stats['prices_inserted']}")
        logger.info(f"  Metric records inserted: {stats['metrics_inserted']}")
        logger.info("=" * 50)

    except KeyboardInterrupt:
        logger.info("Seeding interrupted by user.")
        db.commit()  # Commit whatever we have so far
    except Exception as e:
        logger.error(f"Seeding failed: {e}", exc_info=True)
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
