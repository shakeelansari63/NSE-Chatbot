import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from dbman.nse_metadata import NSEMetadata
from nse.helper import get_all_market_pre_open, get_stock_details

from .helper import delete_outdated_symbols, save_nse_metadata

logger = logging.getLogger(__name__)

_refresh_lock = threading.Lock()
_MAX_WORKERS = 5
_MAX_PREOPEN_ATTEMPTS = 3
_MAX_SYMBOL_ATTEMPTS = 3
_RETRY_BACKOFF_SECONDS = 1.0


def task_executor(symbol: str, series: str = "EQ") -> bool:
    try:
        stock_detail = get_stock_details(symbol, with_trade=True, series=series)
        if stock_detail is None:
            logger.warning("Skipping %s (%s): no quote data from NSE", symbol, series)
            return False

        # Save the metadat to Database
        save_nse_metadata(
            NSEMetadata(
                symbol=symbol,
                name=stock_detail.metaData.companyName or symbol,
                sector=stock_detail.secInfo.sector or "",
                industry=stock_detail.secInfo.industryInfo or "",
                industry_info=stock_detail.secInfo.basicIndustry or "",
                total_traded_volume_in_lakhs=stock_detail.tradeInfo.totalTradedVolume or 0,
                total_traded_value_in_crore=stock_detail.tradeInfo.totalTradedValue or 0,
                total_market_cap_in_crore=stock_detail.tradeInfo.totalMarketCap or 0,
                refresh_dtm=datetime.now(),
            )
        )
        return True
    except Exception:
        logger.exception("Failed to refresh metadata for %s (%s)", symbol, series)
        return False


def refresh_market_metadata():
    if not _refresh_lock.acquire(blocking=False):
        logger.info("NSE metadata refresh is already running; skipping duplicate run")
        return

    try:
        logger.info("Starting NSE metadata refresh")
        market_data = None
        for attempt in range(1, _MAX_PREOPEN_ATTEMPTS + 1):
            market_data = get_all_market_pre_open()
            if market_data:
                break
            if attempt < _MAX_PREOPEN_ATTEMPTS:
                delay = _RETRY_BACKOFF_SECONDS * attempt
                logger.warning(
                    "No market pre-open data from NSE (attempt %d/%d); retrying in %.1fs",
                    attempt,
                    _MAX_PREOPEN_ATTEMPTS,
                    delay,
                )
                time.sleep(delay)

        # Skip if no market data found after retries
        if not market_data:
            logger.warning(
                "Skipping metadata refresh: no market pre-open data from NSE after %d attempts",
                _MAX_PREOPEN_ATTEMPTS,
            )
            return

        # Get list of market symbols and their trading series
        markets = [
            (market.symbol, market.series or "EQ")
            for market in market_data
            if market.symbol is not None
        ]

        if not markets:
            logger.warning(
                "Skipping metadata refresh: NSE pre-open data has no symbols"
            )
            return

        market_symbols = [symbol for symbol, _ in markets]
        logger.info("Refreshing metadata for %d symbols", len(markets))

        # Run in multi thread to get and save metadata, then retry any symbols
        # that were not updated with progressively lower concurrency.
        pending = markets
        updated = 0
        for attempt in range(1, _MAX_SYMBOL_ATTEMPTS + 1):
            if not pending:
                break

            if attempt > 1:
                delay = _RETRY_BACKOFF_SECONDS * (attempt - 1)
                logger.info(
                    "Retrying %d symbols not updated (attempt %d/%d) after %.1fs",
                    len(pending),
                    attempt,
                    _MAX_SYMBOL_ATTEMPTS,
                    delay,
                )
                time.sleep(delay)

            max_workers = min(max(1, _MAX_WORKERS // attempt), len(pending))
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                results = list(
                    executor.map(lambda pair: task_executor(*pair), pending)
                )

            failed = [
                pair for pair, ok in zip(pending, results) if not ok
            ]
            updated_now = len(pending) - len(failed)
            updated += updated_now
            logger.info(
                "Metadata refresh attempt %d/%d updated %d/%d symbols (%d pending retry)",
                attempt,
                _MAX_SYMBOL_ATTEMPTS,
                updated_now,
                len(pending),
                len(failed),
            )
            pending = failed

        logger.info("Metadata refresh updated %d/%d symbols", updated, len(markets))

        if pending:
            unrecovered = ", ".join(
                f"{symbol} ({series})" for symbol, series in pending[:50]
            )
            if len(pending) > 50:
                unrecovered += f", ... (+{len(pending) - 50} more)"
            logger.warning(
                "Metadata refresh left %d symbols unrecovered after %d attempts: %s",
                len(pending),
                _MAX_SYMBOL_ATTEMPTS,
                unrecovered,
            )

        # Delete Outdated Symbols
        delete_outdated_symbols(market_symbols)
        logger.info("NSE metadata refresh complete")
    except Exception:
        logger.exception("NSE metadata refresh failed")
    finally:
        _refresh_lock.release()
