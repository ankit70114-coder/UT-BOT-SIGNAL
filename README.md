# AI TRADE MASTER — Zerodha-connected signal-only starter

This version adds a **server-side Zerodha Kite Connect market-data adapter**, a Kite login/callback flow, a Zerodha-backed candle endpoint, and a candlestick chart that marks the latest unified AI signal. It contains **no order-placement implementation**.

## What is connected
- Zerodha Kite Connect login through `/api/zerodha/login`.
- Backend exchanges the one-time request token and holds the access token in server memory.
- Candle history is fetched from Kite Connect and passed into the existing EMA/Fibonacci/S-R/Bollinger/Volume/ADX scoring engine.
- Website chart uses the selected data source's OHLC candles and displays the latest BUY/SELL/WAIT marker and trade-plan reference values.
- Yahoo Finance remains available as a fallback source.

## Important distinction: Kite MCP vs custom website
Zerodha's hosted Kite MCP endpoint is designed for MCP-compatible AI clients. This custom FastAPI website integration uses the official Kite Connect API/Python client directly on the backend; it is not an MCP client. Zerodha's hosted MCP endpoint is `https://mcp.kite.trade/mcp`.

## Setup
1. Create a Kite Connect app in the Zerodha developer console.
2. Set its registered Redirect URL to exactly:
   `http://127.0.0.1:8000/api/zerodha/callback`
   (For deployment, use your own HTTPS domain and matching callback URL.)
3. Copy `.env.example` to `backend/.env` or export the variables in your server environment:
   - `KITE_API_KEY`
   - `KITE_API_SECRET`
4. Install and run with Docker (recommended):
   ```bash
   cp .env.example .env
   # Add your Kite credentials to .env
   docker compose up --build
   ```
   Open `http://127.0.0.1:8001`, start the dashboard, and open `/api/zerodha/login` through the UI.

   Manual setup:
   ```bash
   cd backend
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   source .venv/bin/activate
   pip install -r requirements.txt
   uvicorn main:app --reload
   ```
5. Serve the frontend from the same origin as the API:
   ```bash
   cd frontend
   python -m http.server 8001
   ```
   For local testing, use a reverse proxy so `/api/*` requests from the frontend reach the FastAPI server, or serve the frontend through the same origin. The included frontend uses relative `/api` paths.
6. Open `/api/zerodha/login`, sign in on Zerodha, approve, and return to the callback page.
7. Open the dashboard, select Zerodha, enter a symbol such as `RELIANCE` and exchange `NSE`, then load the chart.

## Zerodha plan and access
Kite Connect Personal/free does not include live WebSocket market data or historical candle access. The paid Connect plan lists real-time WebSocket streaming and historical candle data. This starter uses historical candle requests for chart refresh; it does not implement a streaming WebSocket feed. Confirm current entitlements and pricing with Zerodha before subscribing.

## Security and limits
- Never put API secret or access token in browser JavaScript, Pine Script, public GitHub, or chat.
- `.env` is not included with credentials. Add it locally and exclude it from version control.
- Access tokens are held in server memory only in this starter. They expire daily and are lost on server restart; reconnect each trading day/restart. Add encrypted secret storage and user authentication before public deployment.
- This is a local-development starter, not a production multi-user brokerage integration. Restrict CORS, use HTTPS, authenticate users, rate-limit endpoints, and protect callback/session handling before deployment.
- No order, modify-order, cancel-order, or auto-trading code is included.
- The Pine Script remains a TradingView-native indicator and calculates from TradingView's own chart feed. Zerodha-backed candles power the website chart; the Pine overlay itself does not ingest Zerodha candles.
- The chart marker represents the latest evaluated signal only; historical backfilled signal markers are not generated in this starter.
- Scores are confluence points, not probability or proven accuracy. Backtest with out-of-sample data, fees and slippage.

## Strategy
EMA 20/50/200, Fibonacci 50/61.8 zone, rolling support/resistance, Bollinger midline, relative volume and ADX/DMI feed the same combined score engine. BUY/SELL require the configured score threshold and directional separation; otherwise WAIT.