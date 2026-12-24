import re
from datetime import datetime
from typing import Any

from fastmcp import FastMCP

from dbman.helper import (
    get_companies_in_specified_industry,
    search_nse_company_by_name_or_symbol_indb,
    search_sector_or_industry_indb,
)
from nse.helper import (
    get_capital_market_state,
    get_stock_corporate_filing_info,
    get_stock_details,
    get_stock_history_for_specific_range,
    get_stock_running_52week_high,
    get_stock_running_52week_low,
    get_weekly_volume_gainers,
)
from nse.models import (
    EquityResponseItem,
    Stock52weekAnalysis,
    StockWeeklyVolumeGainers,
)

mcp = FastMCP()

_SYMBOL_RE = re.compile(r"^[A-Z0-9.-]{1,20}$")
_DATE_RE = re.compile(r"^\d{2}-\d{2}-\d{4}$")


def _validate_symbol(symbol: str) -> str:
    s = symbol.strip().upper()
    if not _SYMBOL_RE.match(s):
        raise ValueError(
            f"Invalid symbol '{symbol}'. Must be 1-20 alphanumeric characters (uppercase), "
            "dots, or hyphens."
        )
    return s


def _validate_date(date_str: str, label: str = "date") -> str:
    d = date_str.strip()
    if not _DATE_RE.match(d):
        raise ValueError(
            f"Invalid {label} '{date_str}'. Must be in DD-MM-YYYY format."
        )
    return d


def _parse_filing_date(date_str: str) -> datetime:
    """Parse a shareholding-pattern date, falling back to the oldest possible date."""
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    return datetime.min


def _format_history_date(value: str) -> str:
    """Normalize NSE date strings (e.g. '30-Oct-2026') to YYYY-MM-DD."""
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return value


# Register MCP
@mcp.tool()
async def check_equity_market_status() -> str:
    """Check whether the Equity / Capital Market is open or closed. Returns a string indicating the market status."""
    market_state = get_capital_market_state()

    if market_state is None:
        return "UNKNOWN: Unable to get Market Status from NSE"

    return str(market_state)


@mcp.tool()
def get_current_stock_price(symbol: str) -> dict[str, Any]:
    """
    Returns the Current price and previous day close price of the given stock symbol.
    If market is closed, CurrentPrice will be the Closing price on market day.

    :PARAMETERS:
        symbol: Stock Symbol

    :RESPONSE:
        {
            "Symbol": <Stock Symbol>,
            "CurrentPrice": <Current or Closing Price>,
            "PreviousClosePrice": <Closing Price on previous market day>,
        }
    """
    symbol = _validate_symbol(symbol)
    stock_detail: EquityResponseItem | None = get_stock_details(symbol)
    market_state = get_capital_market_state()

    if stock_detail is None:
        return {
            "Symbol": symbol,
            "CurrentPrice": "UNKNOWN",
            "PreviousClosePrice": "UNKNOWN",
        }

    if market_state is None:
        return {
            "Symbol": symbol,
            "CurrentPrice": stock_detail.orderBook.lastPrice,
            "PreviousClosePrice": stock_detail.metaData.previousClose,
        }

    if market_state.is_trading_closed:
        return {
            "Symbol": symbol,
            "CurrentPrice": stock_detail.metaData.closePrice,
            "PreviousClosePrice": stock_detail.metaData.previousClose,
        }

    return {
        "Symbol": symbol,
        "CurrentPrice": stock_detail.orderBook.lastPrice,
        "PreviousClosePrice": stock_detail.metaData.previousClose,
    }


@mcp.tool()
def get_stock_history_prices_for_range_not_more_than_1_year(
    symbol: str,
    from_date: str,
    to_date: str,
) -> dict[str, Any] | str:
    """
    Returns the historical prices of a stock for selected date range. Make sure the range is not more than 1 year.
    This tool does not support giving data for range more than 1 year.

    :PARAMETERS:
        symbol: Stock Symbol
        from_date: Range Start Date in DD-MM-YYYY format.
        to_date: Range End Date in DD-MM-YYYY format.

    :RESPONSE:
        {<Symbol>:[
            {
                "date": <Date in YYYY-MM-DD Format>,
                "close": <Closing Price>,
            }, ...
        ],
        "highest": <Highest Price in Date Range>,
        "lowest": <Lowest Price in Date Range>}

    Example Input: symbol="IRCTC", from_date="01-01-2023", to_date="02-01-2023"
    Example Output: {"IRCTC":[
            {"date": "2023-01-01","open": 100.0,"close": 105.0,"high": 110.0,"low": 95.0},
            {"date": "2023-01-02","open": 105.0,"close": 110.0,"high": 115.0,"low": 100.0}
        ], "highest": 120.9, "lowest": 92.0}
    """
    symbol = _validate_symbol(symbol)
    from_date = _validate_date(from_date, "from_date")
    to_date = _validate_date(to_date, "to_date")

    try:
        from_dt = datetime.strptime(from_date, "%d-%m-%Y")
        to_dt = datetime.strptime(to_date, "%d-%m-%Y")
    except ValueError:
        return "Invalid date. Please provide real calendar dates in DD-MM-YYYY format."

    if from_dt > to_dt:
        return "Invalid date range: from_date must be on or before to_date."

    if (to_dt - from_dt).days > 366:
        return "Invalid date range: the range must not be more than 1 year."

    data = get_stock_history_for_specific_range(symbol, from_date, to_date)

    if data is None:
        return "Unable to fetch historical data from NSE"

    if not data:
        return (
            f"No historical data available for '{symbol}' between {from_date} and {to_date}. "
            "Please verify the symbol and make sure the date range includes trading days."
        )

    stock_data = [
        {
            "date": _format_history_date(stock.mtimestamp),
            "close": stock.chClosingPrice,
        }
        for stock in data
    ]

    return {
        symbol: stock_data,
        "highest": max(data, key=lambda x: x.chTradeHighPrice).chTradeHighPrice,
        "lowest": min(data, key=lambda x: x.chTradeLowPrice).chTradeLowPrice,
    }


@mcp.tool()
def get_stock_running_at_52week_high() -> list[dict[str, str]] | str:
    """Returns the list of stock that are currently running at their 52-week high price.

    Example Output: [
            {"TCS" : "Tata Consultancy Services Limited"},
            {"INFY" : "Infosys Limited"}
        ]
    """
    data: list[Stock52weekAnalysis] | None = get_stock_running_52week_high()
    if data is None:
        return "Unable to fetch 52-week high data from NSE"

    return [{item.symbol: item.comapnyName} for item in data]


@mcp.tool()
def get_stock_running_at_52week_low() -> list[dict[str, str]] | str:
    """Returns the list of stocks that are currently running at their 52-week low price.

    Example Output: [
            {"TCS" : "Tata Consultancy Services Limited"},
            {"INFY" : "Infosys Limited"}
        ]
    """
    data: list[Stock52weekAnalysis] | None = get_stock_running_52week_low()
    if data is None:
        return "Unable to fetch 52-week low data from NSE"

    return [{item.symbol: item.comapnyName} for item in data]


@mcp.tool()
def weekly_volume_gainer_stocks() -> list[dict[str, str]] | str:
    """Returns the list of stocks which are weekly volume gainers.

    Example Output: [
            {"TCS" : "Tata Consultancy Services Limited"},
            {"INFY" : "Infosys Limited"}
        ]
    """
    data: list[StockWeeklyVolumeGainers] | None = get_weekly_volume_gainers()
    if data is None:
        return "Unable to fetch weekly volume gainers from NSE"

    return [{item.symbol: item.companyName} for item in data]


@mcp.tool()
def search_nse_stocks_by_name_or_symbol(
    search_key: str,
) -> list[dict[str, str]] | str:
    """
    Search the NSE Database for companies whose name or symbol matches the search key and returns a complete list.
    The search key will be searched in Company name or Symbol and nowhere else.

    :PARAMETERS:
        search_key: The key to search for in the NSE companies list.

    Example Output: [
            {"TCS" : "Tata Consultancy Services Limited"},
            {"INFY" : "Infosys Limited"}
        ]
    """
    search_key = search_key.strip()[:100]
    if not search_key:
        return "Search key cannot be empty."
    companies = search_nse_company_by_name_or_symbol_indb(search_key)

    return [{company.symbol: company.name} for company in companies]


@mcp.tool()
def search_nse_sector_or_industry_keys(search_key: str) -> list[str]:
    """Returns a list of NSE registered Industries keys which match the search key.
    These keys can be used to search companies in specific industry.

    Example Input: "IT"
    Example Output: ["IT - Hardware", "Information Technology"]
    """
    search_key = search_key.strip()[:100]
    if not search_key:
        return []
    return search_sector_or_industry_indb(search_key)


@mcp.tool()
def get_top_stocks_in_industries_by_industry_keys(
    industry_keys: list[str],
    top_n: int | None = 10,
) -> list[dict[str, str]]:
    """
    Search the NSE database for list of companies which operate in provided industry and returns list of top n stocks by market cap.
    !IMPORTANT: The Industry key should match exactly with that in database.
    Use the other provided tool to search keys for industries registered in NSE Database first.

    :PARAMETERS:
        sectors_or_industries: List of sectors or industries to search the company.
        top_n: Optional integer parameter to specify the top number of companies to return. Defaults to 10 if not provided.

    Example Input: ["Information Technology"]
    Example Output: [
            {"TCS" : "Tata Consultancy Services Limited"},
            {"INFY" : "Infosys Limited"}
        ]
    """
    if top_n is None:
        top_n = 10
    if top_n <= 0:
        return []

    return get_companies_in_specified_industry(industry_keys, top_n)


@mcp.tool()
def analyse_stock_corporate_filings_financial_results_and_actions(
    symbol: str,
) -> dict[str, Any]:
    """Returns a dictionary containing last board meeting detail, latest financial results,
    corporate actions like dividend, last few announcements and Shareholding pattern for a given stock symbol.

    :PARAMETERS:
        symbol: The stock symbol to search for.

    Example Input: "TCS"
    Example Output: {
        "Latest Board Meeting": "<Details of latest board meeting>",
        "Latest Financial Results": "<Latest Financial Results>",
        "Latest Corporate Actions": "<Corporate Actions like dividend etc>",
        "Latest Shareholding Pattern": <Current Shareholding Pattern like percent share held by public / employees>,
    }
    """
    symbol = _validate_symbol(symbol)
    detail = get_stock_corporate_filing_info(symbol)

    if detail is None:
        return {"Error": f"Corporate filings not found for {symbol}"}

    # Latest Board Meeting annnouncement
    latest_board_meeting = (
        detail.borad_meeting.data[0] if len(detail.borad_meeting.data) > 0 else None
    )

    latest_board_meeting_details = (
        f"{latest_board_meeting.meetingdate}: {latest_board_meeting.purpose}"
        if latest_board_meeting
        else "No Information Available"
    )

    # Latest Financial Results
    latest_financial_results = (
        detail.financial_results.data[0]
        if len(detail.financial_results.data) > 0
        else None
    )

    latest_financial_results_details = (
        f"from: {latest_financial_results.from_date if latest_financial_results.from_date else 'NA'}, "
        + f"to: {latest_financial_results.to_date if latest_financial_results.to_date else 'NA'}, "
        + f"income (₹ Crores): {latest_financial_results.income if latest_financial_results.income else 'NA'}, "
        + f"earning per share (₹): {latest_financial_results.reDilEPS if latest_financial_results.reDilEPS else 'NA'}, "
        + f"profit / loss before tax (₹ Crores): {latest_financial_results.reProLossBefTax if latest_financial_results.reProLossBefTax else 'NA'}, "
        + f"net profit / loss (₹ Crores): {latest_financial_results.proLossAftTax if latest_financial_results.proLossAftTax else 'NA'}"
        if latest_financial_results
        else "No Information Available"
    )

    # Take Top 5 Corporate Actions
    latest_corporate_actions = (
        detail.corporate_actions.data[:5]
        if len(detail.corporate_actions.data) > 5
        else detail.corporate_actions.data
    )

    latest_corporate_actions_details = (
        ", ".join(
            [
                f"{action.exdate}: {action.purpose}"
                for action in latest_corporate_actions
            ]
        )
        if latest_corporate_actions
        else "No Information Available"
    )

    # Take latest Shareholding Pattern
    shareholdings = detail.shareholdings_patterns.data
    if shareholdings:
        latest_shareholding_pattern_date, latest_shareholding_pattern = max(
            shareholdings.items(),
            key=lambda x: _parse_filing_date(x[0]),
        )
    else:
        latest_shareholding_pattern_date, latest_shareholding_pattern = None, None

    shareholding_entries = [
        f"{name}: {value.strip()}%"
        for shareholder in (latest_shareholding_pattern or [])
        for name, value in shareholder.items()
    ]
    latest_shareholding_pattern_details = (
        f"date: {latest_shareholding_pattern_date}, "
        + ", ".join(shareholding_entries)
        if shareholding_entries
        else "No Information Available"
    )

    # Return Final Detail
    return {
        "Latest Board Meeting": latest_board_meeting_details,
        "Financial Results": latest_financial_results_details,
        "Corporate Actions": latest_corporate_actions_details,
        "Shareholding Pattern": latest_shareholding_pattern_details,
    }
