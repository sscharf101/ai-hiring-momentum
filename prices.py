from __future__ import annotations

from datetime import date, timedelta
import pandas as pd
import yfinance as yf

import config
from db import upsert_prices


def update_prices(years: int = 5) -> int:
    start = date.today() - timedelta(days=365 * years)
    data = yf.download(
        config.TICKER,
        start=start.isoformat(),
        auto_adjust=True,
        progress=False,
        threads=False,
    )
    if data.empty:
        return 0

    close = data["Close"]
    volume = data["Volume"]
    if isinstance(close, pd.DataFrame):
        close = close.iloc[:, 0]
    if isinstance(volume, pd.DataFrame):
        volume = volume.iloc[:, 0]

    out = pd.DataFrame({
        "date": pd.to_datetime(close.index).strftime("%Y-%m-%d"),
        "close": close.to_numpy(dtype=float),
        "volume": volume.to_numpy(dtype=float),
    })
    return upsert_prices(out)
