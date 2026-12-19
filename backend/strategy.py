from __future__ import annotations
import numpy as np
import pandas as pd

WEIGHTS = {"ema": 20, "fib": 15, "sr": 20, "bb": 15, "volume": 15, "trend": 15}

def _rma(series: pd.Series, length: int) -> pd.Series:
    # Wilder's smoothing
    return series.ewm(alpha=1 / length, adjust=False, min_periods=length).mean()

def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    for c in ["Open", "High", "Low", "Close", "Volume"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["Open", "High", "Low", "Close"]).copy()

    d["ema20"] = d["Close"].ewm(span=20, adjust=False).mean()
    d["ema50"] = d["Close"].ewm(span=50, adjust=False).mean()
    d["ema200"] = d["Close"].ewm(span=200, adjust=False).mean()

    d["bb_mid"] = d["Close"].rolling(20).mean()
    sd = d["Close"].rolling(20).std(ddof=0)
    d["bb_upper"] = d["bb_mid"] + 2 * sd
    d["bb_lower"] = d["bb_mid"] - 2 * sd

    d["vol_avg"] = d["Volume"].rolling(20).mean()
    d["vol_ratio"] = d["Volume"] / d["vol_avg"].replace(0, np.nan)

    prev_close = d["Close"].shift(1)
    tr = pd.concat([
        d["High"] - d["Low"],
        (d["High"] - prev_close).abs(),
        (d["Low"] - prev_close).abs()
    ], axis=1).max(axis=1)
    d["atr"] = _rma(tr, 14)

    up = d["High"].diff()
    down = -d["Low"].diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=d.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=d.index)
    atr_safe = d["atr"].replace(0, np.nan)
    d["plus_di"] = 100 * _rma(plus_dm, 14) / atr_safe
    d["minus_di"] = 100 * _rma(minus_dm, 14) / atr_safe
    dx = 100 * (d["plus_di"] - d["minus_di"]).abs() / (d["plus_di"] + d["minus_di"]).replace(0, np.nan)
    d["adx"] = _rma(dx, 14)

    # Rolling swing range used as a practical, non-subjective Fibonacci anchor.
    d["swing_high"] = d["High"].rolling(100, min_periods=20).max()
    d["swing_low"] = d["Low"].rolling(100, min_periods=20).min()
    span = (d["swing_high"] - d["swing_low"]).replace(0, np.nan)
    # Bull retracement zones measured upward from swing low.
    d["fib_382"] = d["swing_high"] - span * 0.382
    d["fib_500"] = d["swing_high"] - span * 0.500
    d["fib_618"] = d["swing_high"] - span * 0.618
    d["fib_786"] = d["swing_high"] - span * 0.786

    # Prior rolling levels avoid using the current candle in the level itself.
    d["support"] = d["Low"].rolling(20).min().shift(1)
    d["resistance"] = d["High"].rolling(20).max().shift(1)
    return d

def analyze(df: pd.DataFrame, symbol: str, interval: str) -> dict:
    if len(df) < 210:
        raise ValueError("At least 210 candles are required for EMA 200 and stable indicators.")
    d = add_indicators(df)
    d = d.dropna(subset=["ema200", "bb_mid", "vol_avg", "atr", "adx", "fib_618", "support", "resistance"])
    if d.empty:
        raise ValueError("Not enough valid candles to calculate the strategy.")
    r = d.iloc[-1]
    p = d.iloc[-2]
    close = float(r.Close)
    atr = float(r.atr) if pd.notna(r.atr) else close * 0.01
    scores = {"buy": {}, "sell": {}}

    # EMA alignment and slope
    if r.ema20 > r.ema50 > r.ema200 and r.ema20 > p.ema20:
        scores["buy"]["ema"] = 20
    elif r.ema20 < r.ema50 < r.ema200 and r.ema20 < p.ema20:
        scores["sell"]["ema"] = 20
    else:
        scores["buy"]["ema"] = scores["sell"]["ema"] = 0

    # Fibonacci: allow a tolerance around 50–61.8% retracement zone.
    fib_low, fib_high = sorted([float(r.fib_618), float(r.fib_500)])
    in_fib = fib_low - 0.15 * atr <= close <= fib_high + 0.15 * atr
    if in_fib and r.ema20 > r.ema50:
        scores["buy"]["fib"] = 15
    elif in_fib and r.ema20 < r.ema50:
        scores["sell"]["fib"] = 15
    else:
        scores["buy"]["fib"] = scores["sell"]["fib"] = 0

    # S/R proximity plus directional candle body / rejection.
    near_support = abs(close - float(r.support)) <= 0.35 * atr
    near_resistance = abs(close - float(r.resistance)) <= 0.35 * atr
    bullish_candle = close > float(r.Open) and close > float(p.Close)
    bearish_candle = close < float(r.Open) and close < float(p.Close)
    if near_support and bullish_candle:
        scores["buy"]["sr"] = 20
    else:
        scores["buy"]["sr"] = 0
    if near_resistance and bearish_candle:
        scores["sell"]["sr"] = 20
    else:
        scores["sell"]["sr"] = 0

    # Bollinger midline confirmation, with candle direction.
    if close > float(r.bb_mid) and bullish_candle:
        scores["buy"]["bb"] = 15
    else:
        scores["buy"]["bb"] = 0
    if close < float(r.bb_mid) and bearish_candle:
        scores["sell"]["bb"] = 15
    else:
        scores["sell"]["bb"] = 0

    # Relative volume; avoid awarding either side without directional candle.
    vol_ok = pd.notna(r.vol_ratio) and float(r.vol_ratio) >= 1.5
    scores["buy"]["volume"] = 15 if vol_ok and bullish_candle else 0
    scores["sell"]["volume"] = 15 if vol_ok and bearish_candle else 0

    # ADX strength + directional index.
    strong_trend = pd.notna(r.adx) and float(r.adx) >= 20
    scores["buy"]["trend"] = 15 if strong_trend and r.plus_di > r.minus_di else 0
    scores["sell"]["trend"] = 15 if strong_trend and r.minus_di > r.plus_di else 0

    buy_score = sum(scores["buy"].values())
    sell_score = sum(scores["sell"].values())
    threshold = 70
    if buy_score >= threshold and buy_score >= sell_score + 15:
        signal = "BUY"
        stop = min(float(r.Low), float(r.support)) - 0.25 * atr
        risk = max(close - stop, 0.5 * atr)
        stop = close - risk
    elif sell_score >= threshold and sell_score >= buy_score + 15:
        signal = "SELL"
        stop = max(float(r.High), float(r.resistance)) + 0.25 * atr
        risk = max(stop - close, 0.5 * atr)
        stop = close + risk
    else:
        signal, stop, risk = "WAIT", None, None

    targets = {}
    if signal == "BUY":
        targets = {"target_1_2R": round(close + 2 * risk, 4), "target_2_3R": round(close + 3 * risk, 4)}
    elif signal == "SELL":
        targets = {"target_1_2R": round(close - 2 * risk, 4), "target_2_3R": round(close - 3 * risk, 4)}

    def val(x):
        return round(float(x), 4) if pd.notna(x) else None

    return {
        "symbol": symbol, "interval": interval, "signal": signal,
        "buy_score": buy_score, "sell_score": sell_score,
        "score_is_probability": False, "threshold": threshold,
        "price": val(r.Close), "entry_reference": val(r.Close),
        "stop_loss": val(stop) if stop is not None else None,
        "targets": targets,
        "indicators": {
            "ema20": val(r.ema20), "ema50": val(r.ema50), "ema200": val(r.ema200),
            "fib_500": val(r.fib_500), "fib_618": val(r.fib_618),
            "support": val(r.support), "resistance": val(r.resistance),
            "bb_upper": val(r.bb_upper), "bb_mid": val(r.bb_mid), "bb_lower": val(r.bb_lower),
            "volume_ratio": val(r.vol_ratio), "adx": val(r.adx),
            "plus_di": val(r.plus_di), "minus_di": val(r.minus_di), "atr": val(r.atr)
        },
        "component_scores": {"buy": scores["buy"], "sell": scores["sell"]},
        "last_candle": str(d.index[-1]),
        "disclaimer": "Rule-based confluence score, not a probability or guaranteed-accuracy estimate."
    }
