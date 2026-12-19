from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, HTMLResponse
from datetime import datetime
import os
import yfinance as yf
import pandas as pd
from dotenv import load_dotenv
from strategy import analyze
from zerodha_adapter import (
    get_candles, login_url, exchange_request_token,
    ZerodhaNotConfigured
)

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

app = FastAPI(title="AI TRADE MASTER Unified Signals", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict to your deployed website domain in production.
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

PERIODS = {"5m": "5d", "15m": "60d", "30m": "60d", "1h": "730d", "1d": "2y"}
INTERVALS = set(PERIODS)

@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": "AI TRADE MASTER Unified Signals",
        "mode": "signals-only",
        "zerodha_configured": bool(os.getenv("KITE_API_KEY")),
        "zerodha_connected": bool(getattr(app.state, "kite_access_token", None)),
    }

@app.get("/api/zerodha/login")
def zerodha_login():
    try:
        return RedirectResponse(login_url())
    except ZerodhaNotConfigured as e:
        raise HTTPException(503, str(e))

@app.get("/api/zerodha/callback", response_class=HTMLResponse)
def zerodha_callback(request_token: str = Query(...)):
    try:
        app.state.kite_access_token = exchange_request_token(request_token)
        return HTMLResponse(
            "<h2>Zerodha connected successfully</h2>"
            "<p>AI TRADE MASTER can now read market candles. You may close this tab.</p>"
            "<p>Connection is read-only in this project; no order APIs are implemented.</p>"
        )
    except Exception as e:
        raise HTTPException(400, f"Zerodha login failed: {type(e).__name__}: {e}")

def _get_market_frame(source: str, symbol: str, interval: str, exchange: str):
    if source == "zerodha":
        token = getattr(app.state, "kite_access_token", None)
        if not token:
            raise HTTPException(401, "Zerodha is not connected. Open /api/zerodha/login first.")
        try:
            return get_candles(token, symbol, exchange, interval)
        except ValueError as e:
            raise HTTPException(422, str(e))
        except Exception as e:
            raise HTTPException(502, f"Zerodha market-data error: {type(e).__name__}: {e}")
    ticker = yf.Ticker(symbol.upper())
    hist = ticker.history(period=PERIODS[interval], interval=interval, auto_adjust=True)
    if hist is None or hist.empty:
        raise HTTPException(422, "No market data returned. Check Yahoo ticker and interval.")
    return hist

@app.get("/api/analyze")
def analyze_symbol(
    symbol: str = Query("RELIANCE", min_length=1, max_length=30),
    interval: str = Query("15m"),
    source: str = Query("zerodha"),
    exchange: str = Query("NSE"),
):
    if interval not in INTERVALS:
        raise HTTPException(400, f"Unsupported interval. Choose from {sorted(INTERVALS)}")
    if source not in {"zerodha", "yahoo"}:
        raise HTTPException(400, "source must be zerodha or yahoo")
    try:
        frame = _get_market_frame(source, symbol, interval, exchange)
        result = analyze(frame, f"{exchange.upper()}:{symbol.upper()}" if source == "zerodha" else symbol.upper(), interval)
        result["data_source"] = source
        result["exchange"] = exchange.upper() if source == "zerodha" else None
        return result
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(502, f"Market-data request failed: {type(e).__name__}: {e}")

@app.get("/api/chart")
def chart_data(
    symbol: str = Query("RELIANCE", min_length=1, max_length=30),
    interval: str = Query("15m"),
    source: str = Query("zerodha"),
    exchange: str = Query("NSE"),
):
    if interval not in INTERVALS:
        raise HTTPException(400, f"Unsupported interval. Choose from {sorted(INTERVALS)}")
    if source not in {"zerodha", "yahoo"}:
        raise HTTPException(400, "source must be zerodha or yahoo")
    frame = _get_market_frame(source, symbol, interval, exchange)
    result = analyze(frame, f"{exchange.upper()}:{symbol.upper()}" if source == "zerodha" else symbol.upper(), interval)
    candles = []
    for ts, row in frame.tail(350).iterrows():
        stamp = pd.Timestamp(ts)
        if stamp.tzinfo is not None:
            stamp = stamp.tz_convert("UTC")
        candles.append({
            "time": int(stamp.timestamp()),
            "open": float(row["Open"]), "high": float(row["High"]),
            "low": float(row["Low"]), "close": float(row["Close"]),
        })
    return {"candles": candles, "analysis": result, "data_source": source}

@app.get("/")
def root():
    return {"message": "AI TRADE MASTER API. Open /docs or /api/health"}