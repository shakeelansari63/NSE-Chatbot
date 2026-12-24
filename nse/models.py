import logging
import re
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, RootModel, field_validator

logger = logging.getLogger(__name__)

_UNIT_MULTIPLIERS: dict[str, float] = {
    "k": 1e3,
    "thousand": 1e3,
    "l": 1e5,
    "lakh": 1e5,
    "lakhs": 1e5,
    "m": 1e6,
    "million": 1e6,
    "cr": 1e7,
    "crore": 1e7,
    "crores": 1e7,
    "b": 1e9,
    "billion": 1e9,
    "t": 1e12,
}


def _parse_nse_number(value: Any) -> Any:
    """Parse NSE values that may be formatted strings (e.g. '107.19 L', '367.70 Cr')."""
    if not isinstance(value, str):
        return value

    cleaned = value.strip().replace(",", "")
    if not cleaned:
        return value

    match = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*([A-Za-z]*)", cleaned)
    if not match:
        return value

    number = float(match.group(1))
    unit = match.group(2).lower()
    if not unit:
        return number

    multiplier = _UNIT_MULTIPLIERS.get(unit)
    if multiplier is None:
        return value

    return number * multiplier


class MarketStatus(StrEnum):
    OPEN = "Open"
    CLOSED = "Closed"
    CLOSE = "Close"
    PRE_OPEN = "Pre-Open"
    UNKNOWN = "Unknown"

    @classmethod
    def _missing_(cls, value: object) -> "MarketStatus":
        """Map unexpected NSE status strings onto a known member.

        NSE occasionally reports variants we don't model exactly (e.g. casing,
        separators, "Pre-Open Market"). Rather than failing validation for the
        whole payload, normalise what we can and fall back to UNKNOWN.
        """
        if isinstance(value, str):
            normalized = re.sub(r"[^a-z]", "", value.lower())
            aliases = {
                "open": cls.OPEN,
                "marketisopen": cls.OPEN,
                "closed": cls.CLOSED,
                "marketisclosed": cls.CLOSED,
                "close": cls.CLOSE,
                "normalmarkethasclosed": cls.CLOSE,
                "preopen": cls.PRE_OPEN,
                "preopenmarket": cls.PRE_OPEN,
                "preopensession": cls.PRE_OPEN,
            }
            if normalized in aliases:
                return aliases[normalized]

        logger.warning("Unrecognised NSE market status %r, falling back to UNKNOWN", value)
        return cls.UNKNOWN

    @property
    def is_trading_closed(self) -> bool:
        """True only when NSE reports final traded prices.

        UNKNOWN is deliberately not treated as closed: the NSE quote still carries
        the latest available price, so callers should prefer it over closePrice.
        """
        return self in (MarketStatus.CLOSED, MarketStatus.CLOSE)


class FlexibleBaseModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class MarketState(FlexibleBaseModel):
    market: str
    marketStatus: MarketStatus
    tradeDate: str
    index: str
    last: float | str
    variation: float | str
    percentChange: float | str
    marketStatusMessage: str


class MarketStatusApiResp(FlexibleBaseModel):
    marketState: list[MarketState]


class MarketStatusMcp(FlexibleBaseModel):
    market: str
    marketStatus: MarketStatus
    tradeDate: str
    marketStatusMessage: str


class MarketPreOpenApiResponseMetadata(FlexibleBaseModel):
    symbol: str | None
    identifier: str | None
    series: str | None = None
    purpose: Any
    lastPrice: float | None
    change: float | None
    pChange: float | None
    previousClose: float | None
    finalQuantity: float | None
    totalTurnover: float | None
    marketCap: Any
    yearHigh: float | None
    yearLow: float | None
    iep: float | None
    chartTodayPath: Any | None = None


class MarketPreOpenApiResponseData(FlexibleBaseModel):
    metadata: MarketPreOpenApiResponseMetadata
    detail: Any


class MarketPreOpenApiResponse(FlexibleBaseModel):
    declines: int | None
    unchanged: float | None
    data: list[MarketPreOpenApiResponseData]
    advances: float | None
    timestamp: str | None
    totalTradedValue: float | None
    totalmarketcap: float | None
    totalTradedVolume: float | None


class MarketPreOpenMcp(FlexibleBaseModel):
    symbol: str | None
    identifier: str | None
    series: str | None = None
    lastPrice: float | None
    change: float | None
    pChange: float | None
    previousClose: float | None
    finalQuantity: float | None
    totalTurnover: float | None
    yearHigh: float | None
    yearLow: float | None


class StockInfo(FlexibleBaseModel):
    symbol: str
    companyName: str
    industry: str
    activeSeries: list[str]
    debtSeries: list[Any]
    isFNOSec: bool
    isCASec: bool
    isSLBSec: bool
    isDebtSec: bool
    isSuspended: bool
    tempSuspendedSeries: list[Any]
    isETFSec: bool
    isDelisted: bool
    listingDate: str
    isMunicipalBond: bool
    isHybridSymbol: bool
    identifier: str


class IntraDayHighLow(FlexibleBaseModel):
    min: float
    max: float
    value: float


class WeekHighLow(FlexibleBaseModel):
    min: float
    minDate: str
    max: float
    maxDate: str
    value: float


class PriceInfo(FlexibleBaseModel):
    lastPrice: float
    change: float
    pChange: float
    previousClose: float
    open: float
    close: float
    vwap: float
    stockIndClosePrice: float
    lowerCP: str
    upperCP: str
    pPriceBand: str
    basePrice: float
    intraDayHighLow: IntraDayHighLow
    weekHighLow: WeekHighLow
    iNavValue: Any
    checkINAV: bool
    tickSize: float
    ieq: str


class IndustryInfo(FlexibleBaseModel):
    macro: str
    sector: str
    industry: str
    basicIndustry: str


class PreopenItem(FlexibleBaseModel):
    price: float
    buyQty: int
    sellQty: int
    iep: bool | None = None


class Ato(FlexibleBaseModel):
    buy: int
    sell: int


class PreOpenMarket(FlexibleBaseModel):
    preopen: list[PreopenItem]
    ato: Ato
    IEP: float
    totalTradedVolume: int
    finalPrice: float
    finalQuantity: int
    lastUpdateTime: str
    totalBuyQuantity: int
    totalSellQuantity: int
    atoBuyQty: int
    atoSellQty: int
    Change: float
    perChange: float
    prevClose: float


class OrderBookAskBidInfo(FlexibleBaseModel):
    price: float
    quantity: float


class OrderBookTradeInfo(FlexibleBaseModel):
    activeSeries: str = "EQ"
    cmAnnualVolatility: str | float = "0"
    cmDailyVolatility: str | float = "0"
    ffmc: float = 0
    impactCost: float = 0
    totalMarketCap: float = 0
    totalTradedValue: float = 0
    totalTradedVolume: float = 0


class MarketDepotOrderBookInfo(FlexibleBaseModel):
    bid: list[OrderBookAskBidInfo]
    ask: list[OrderBookAskBidInfo]
    open: float
    totalBuyQuantity: float
    totalSellQuantity: float
    tradeInfo: OrderBookTradeInfo


class SecurityWiseDelPosInfo(FlexibleBaseModel):
    deliveryQuantity: float
    deliveryToTradedQuantity: float
    quantityTraded: float
    secWiseDelPosDate: str
    seriesRemarks: Any


class StockTradeDetailResponse(FlexibleBaseModel):
    bulkBlockDeals: list[Any]
    marketDeptOrderBook: MarketDepotOrderBookInfo
    noBlockDeals: Any
    securityWiseDP: SecurityWiseDelPosInfo


class StockDetailResponse(FlexibleBaseModel):
    info: StockInfo
    metadata: Any
    securityInfo: Any
    sddDetails: Any
    currentMarketType: str
    priceInfo: PriceInfo
    industryInfo: IndustryInfo
    preOpenMarket: PreOpenMarket
    tradeInfo: OrderBookTradeInfo


class StockHistoryData(FlexibleBaseModel):
    chSymbol: str
    chSeries: str
    mtimestamp: str
    chTradeHighPrice: float
    chTradeLowPrice: float
    chOpeningPrice: float
    chClosingPrice: float


class StockHistoryDataResponse(RootModel[list[StockHistoryData]]):
    pass


class Stock52weekAnalysis(FlexibleBaseModel):
    symbol: str
    series: str
    comapnyName: str
    new52WHL: float
    prev52WHL: float
    prevHLDate: str
    ltp: float
    prevClose: float
    change: float
    pChange: float


class Stock52WeekHighResponse(FlexibleBaseModel):
    high: float
    data: list[Stock52weekAnalysis]
    timestamp: str | None = None


class Stock52WeekLowResponse(FlexibleBaseModel):
    low: float
    data: list[Stock52weekAnalysis]
    timestamp: str | None = None


class StockWeeklyVolumeGainers(FlexibleBaseModel):
    symbol: str
    companyName: str
    volume: float
    week1AvgVolume: float
    week1volChange: float
    week2AvgVolume: float
    week2volChange: float
    ltp: float
    pChange: float
    turnover: float

    @field_validator("volume", "turnover", mode="before")
    @classmethod
    def _parse_formatted_numbers(cls, value: Any) -> Any:
        # NSE now returns formatted strings like "107.19 L" and "367.70 Cr".
        return _parse_nse_number(value)


class StockWeeklyVolumeGainerResponse(FlexibleBaseModel):
    data: list[StockWeeklyVolumeGainers]
    timestamp: str | None = None


class CorporateBoardMeetingData(FlexibleBaseModel):
    meetingdate: str
    purpose: str
    symbol: str


class CorporateBoardMeetingInfo(FlexibleBaseModel):
    data: list[CorporateBoardMeetingData]


class CorporateActionsData(FlexibleBaseModel):
    exdate: str
    purpose: str
    symbol: str


class CorporateActionsInfo(FlexibleBaseModel):
    data: list[CorporateActionsData]


class CorporateFinancialResultsData(FlexibleBaseModel):
    from_date: str | None
    to_date: str | None
    income: str | float | None
    expenditure: str | float | None
    reProLossBefTax: str | float | None
    proLossAftTax: str | float | None
    reDilEPS: str | float | None


class CorporateFinancialResultsInfo(FlexibleBaseModel):
    data: list[CorporateFinancialResultsData]


class CorporateLatestAnnouncementsData(FlexibleBaseModel):
    broadcastdate: str
    subject: str
    symbol: str


class CorporateLatestAnnouncementsInfo(FlexibleBaseModel):
    data: list[CorporateLatestAnnouncementsData]


class CorporateShareHoldingPatternInfo(FlexibleBaseModel):
    data: dict[str, list[dict[str, str]]]


class CorporateFilingInfoResponse(FlexibleBaseModel):
    borad_meeting: CorporateBoardMeetingInfo
    corporate_actions: CorporateActionsInfo
    financial_results: CorporateFinancialResultsInfo
    latest_announcements: CorporateLatestAnnouncementsInfo
    shareholdings_patterns: CorporateShareHoldingPatternInfo


# ─── New NSE Quote API models (GetQuoteApi / getSymbolData) ────────────────


class EquityOrderBook(FlexibleBaseModel):
    buyPrice1: float | None = 0
    buyQuantity1: int | None = 0
    buyPrice2: float | None = 0
    buyQuantity2: int | None = 0
    buyPrice3: float | None = 0
    buyQuantity3: int | None = 0
    buyPrice4: float | None = 0
    buyQuantity4: int | None = 0
    buyPrice5: float | None = 0
    buyQuantity5: int | None = 0
    sellPrice1: float | None = 0
    sellQuantity1: int | None = 0
    sellPrice2: float | None = 0
    sellQuantity2: int | None = 0
    sellPrice3: float | None = 0
    sellQuantity3: int | None = 0
    sellPrice4: float | None = 0
    sellQuantity4: int | None = 0
    sellPrice5: float | None = 0
    sellQuantity5: int | None = 0
    lastPrice: float | None = None
    totalBuyQuantity: int | None = 0
    totalSellQuantity: int | None = 0
    perBuyQty: int | None = 0
    perSellQty: int | None = 0


class EquityMetaData(FlexibleBaseModel):
    identifier: str | None = None
    companyName: str | None = None
    isinCode: str | None = None
    symbol: str | None = None
    series: str | None = None
    marketType: str | None = None
    open: float | None = None
    dayHigh: float | None = None
    dayLow: float | None = None
    previousClose: float | None = None
    averagePrice: float | None = None
    change: float | None = None
    basePrice: float | None = None
    closePrice: float | None = None
    indicativeClose: float | None = None
    ic_change: float | None = None
    ic_pchange: float | None = None
    spoChange: float | None = None
    spoPchange: float | None = None
    symbolStatus: str | None = None
    adjPrice: float | None = None
    iep: float | None = None
    ieq: float | None = None
    pChange: float | None = None


class EquityTradeInfo(FlexibleBaseModel):
    totalTradedVolume: float | None = 0
    totalTradedValue: float | None = 0
    series: str | None = None
    lastPrice: float | None = None
    issuedSize: float | None = None
    basePrice: float | None = None
    ffmc: float | None = None
    faceValue: float | None = None
    impactCost: float | None = None
    deliveryToTradedQuantity: float | None = None
    applicableMargin: float | None = None
    marketLot: Any = None
    quantitytraded: float | None = None
    deliveryquantity: float | None = None
    totalMarketCap: float | None = 0
    secwisedelposdate: str | None = None


class EquityPriceInfo(FlexibleBaseModel):
    yearHightDt: str | None = None
    yearLowDt: str | None = None
    yearHigh: float | None = None
    yearLow: float | None = None
    cmDailyVolatility: str | float | None = None
    cmAnnualVolatility: str | float | None = None
    tickSize: float | None = None
    inav: float | None = None
    isINav: str | None = None
    priceBand: str | None = None
    ppriceBand: str | None = None


class EquitySecInfo(FlexibleBaseModel):
    secStatus: str | None = None
    listingDate: str | None = None
    pdSectorInd: str | None = None
    pdSectorPe: str | float | None = None
    pdSymbolPe: str | float | None = None
    isSuspended: str | None = None
    basicIndustry: str | None = None
    index: str | None = None
    deliveryQuantity: str | float | None = None
    deliveryTotradedQuantity: str | float | None = None
    securityvar: str | None = None
    indexvar: str | None = None
    extremelossMargin: str | None = None
    varMargin: str | None = None
    adhocMargin: str | None = None
    applicableMargin: str | None = None
    bondType: Any = None
    issueDesc: str | None = None
    issueDate: Any = None
    maturityDate: Any = None
    couponRate: Any = None
    nxtIpDate: Any = None
    creditRating: Any = None
    macro: str | None = None
    sector: str | None = None
    industryInfo: str | None = None
    indexList: list[str] | None = None
    boardStatus: str | None = None
    tradingSegment: str | None = None
    sessionNo: Any = None
    classShare: str | None = None
    nameOfComplianceOfficer: Any = None
    sddcompliance: Any = None


class EquityResponseItem(FlexibleBaseModel):
    orderBook: EquityOrderBook
    metaData: EquityMetaData
    tradeInfo: EquityTradeInfo
    priceInfo: EquityPriceInfo
    secInfo: EquitySecInfo
    lastUpdateTime: str | None = None


class StockQuoteResponse(FlexibleBaseModel):
    equityResponse: list[EquityResponseItem]
