"""Provider registry: which provider serves what."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.domains.market_data.providers.nse import (
    NseCalendarProvider,
    NseCorporateActionProvider,
    NseFoBhavcopyProvider,
    NseInstrumentProvider,
)
from app.domains.market_data.providers.nse_http import NseHttpClient
from app.domains.market_data.types import CalendarProvider, CandleProvider, CorporateActionProvider


@dataclass
class ProviderRegistry:
    instruments: NseInstrumentProvider
    fo_bhavcopy: NseFoBhavcopyProvider
    candles: dict[str, CandleProvider] = field(default_factory=dict)  # timeframe -> provider
    calendar: Optional[CalendarProvider] = None
    corporate_actions: Optional[CorporateActionProvider] = None


def default_registry() -> ProviderRegistry:
    http = NseHttpClient()
    return ProviderRegistry(
        instruments=NseInstrumentProvider(http),
        fo_bhavcopy=NseFoBhavcopyProvider(http),
        calendar=NseCalendarProvider(http),
        corporate_actions=NseCorporateActionProvider(http),
    )
