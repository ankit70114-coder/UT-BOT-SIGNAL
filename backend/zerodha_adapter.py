from __future__ import annotations
import os
from datetime import datetime, timedelta
import pandas as pd
from kiteconnect import KiteConnect

INTERVAL_MAP = {
    "5m": "5minute",
    "15m": "15minute",
    "30m": "30minute",
    "1h": "60minute",
    "1d": "day",
}

class ZerodhaNotConfigured(RuntimeError):
    pass

def make_kite() -> KiteConnect:
    api_key = os.getenv("KITE_API_KEY", "").strip()
    if not api_key:
        raise ZerodhaNotConfigured("KITE_API_KEY backend environment variable is not set.")
    return KiteConnect(api_key=api_key)

def login_url() -> str:
    return make_kite().login_url()

def exchange_request_token(request_token: str) -> str:
    api_key = os.getenv("KITE_API_KEY", "").strip()
    api_secret = os.getenv("KITE_API_SECRET", "").strip()
    if not api_key or not api_secret:
        raise ZerodhaNotConfigured("Set KITE_API_KEY and KITE_API_SECRET on the backend.")
    kite = KiteConnect(api_key=api_key)
    session = kite.generate_session(request_token, api_secret=api_secret)
    return session["access_token"]

def get_candles(access_token: str, symbol: str, exchange: str, interval: str) -> pd.DataFrame:
    if interval not in INTERVAL_MAP:
        raise ValueError(f"Unsupported interval: {interval}")
    kite = make_kite()
    kite.set_access_token(access_token)
    instrument = f"{exchange.upper()}:{symbol.upper()}"
    quote = kite.ltp([instrument])
    item = quote.get(instrument)
    if not item:
        raise ValueError(f"Zerodha instrument not found: {instrument}")
    token = int(item["instrument_token"])
    now = datetime.now()
    # Kite intraday history has a shorter retention window than daily candles.
    start = now - timedelta(days=60 if interval != "1d" else 730)
    rows = kite.historical_data(
        instrument_token=token,
        from_date=start,
        to_date=now,
        interval=INTERVAL_MAP[interval],
        continuous=False,
        oi=False,
    )
    if not rows:
        raise ValueError(f"No candles returned by Zerodha for {instrument} ({interval}).")
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date")
    df = df.rename(columns={
        "open": "Open", "high": "High", "low": "Low",
        "close": "Close", "volume": "Volume"
    })
    return df[["Open", "High", "Low", "Close", "Volume"]].dropna()