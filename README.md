# TradeMind AI

**TradeMind AI** is a full-stack, AI-powered live trading analysis Android application (**Flutter**) backed by a **Python + FastAPI** quantitative backend, **PostgreSQL/SQLite** persistence, **Redis** caching (with in-memory TTL fallback), three real trained ML/DL models (**XGBoost**, **PyTorch LSTM**, **Random Forest**), and a **tool-grounded conversational AI Trading Analyst**.

---

## Verified Android Release APK

- **GitHub Direct APK Download:** [Download `app-release.apk` (`apk-release` branch)](https://github.com/manikandan39052-creator/Trading-analyser/raw/apk-release/app-release.apk)
- **GitHub Release Page:** [TradeMind AI v1.0.0](https://github.com/manikandan39052-creator/Trading-analyser/releases/tag/v1.0.0)
- **Local Build Path:** `mobile/build/app/outputs/flutter-apk/app-release.apk`
- **File size:** `54.4 MB` (`52 MiB`)
- **Package ID:** `com.trademind.trademind_ai` (`TradeMind AI` v1.0.0+1)
- **Min / Target SDK:** Android 7.0 (API 24) / API 36
- **SHA-256:** `5c8b91e5a80f22b8046c5f27eedf7770c3b4d26bd6ca939fa242d3a99d6d6c34`
- **Signature:** Verified (`apksigner verify` — APK Signature Scheme v2)
- **Signing Note:** Signed with Flutter's default debug signing key so it installs directly on Android phones. Replace with a production upload keystore in `mobile/android/app/build.gradle.kts` before Google Play Store distribution.

### Install on Android
1. Copy `app-release.apk` to your Android device (or run `adb install -r mobile/build/app/outputs/flutter-apk/app-release.apk`).
2. Allow **Install unknown apps** for your file manager if prompted.
3. Open **TradeMind AI**, go to **Profile → Backend & API Connection**, and enter your running FastAPI server URL (default is `http://10.0.2.2:8000` for Android Emulator).

---

## Project Structure

```
Trading-analyser/
├── docker-compose.yml          # FastAPI + PostgreSQL 16 + Redis 7
├── backend/
│   ├── main.py                 # FastAPI app, CORS, rate-limiting, WebSockets
│   ├── config.py               # Environment settings (.env)
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── .env.example            # Provider, LLM, DB, Redis, FCM config template
│   ├── api/routes.py           # All REST endpoints
│   ├── authentication/auth.py  # JWT + bcrypt auth
│   ├── database/
│   │   ├── models.py           # All 12 SQLAlchemy ORM tables
│   │   └── db.py               # Session, asset seed catalog, Redis/TTL cache
│   ├── market_providers/
│   │   ├── base.py             # Provider ABC, validator, trading hours
│   │   ├── binance_provider.py # Real-time public crypto (data-api.binance.vision)
│   │   ├── yahoo_provider.py   # Delayed public NSE/BSE, US, Forex feeds
│   │   ├── paid_providers.py   # Twelve Data, Alpaca, Upstox, Zerodha Kite
│   │   └── manager.py          # Routing, caching, DB candle persistence
│   ├── technical_analysis/     # RSI, MACD, EMA 9/20/50/200, SMA, BB, ATR, VWAP, OBV, S/R, Volume, Momentum, Volatility
│   ├── ml_engine/
│   │   ├── features.py         # Strictly causal feature engineering (zero lookahead)
│   │   ├── lstm_net.py         # PyTorch dual-head LSTM
│   │   ├── trainer.py          # Chronological walk-forward training pipeline
│   │   └── artifacts/          # Trained XGBoost, LSTM, Random Forest + scaler + manifest.json
│   ├── prediction_engine/      # Live inference (honest model_not_ready fallback)
│   ├── risk_engine/            # Volatility, ATR stop, max DD, VaR, CVaR, correlation, position sizing
│   ├── signal_engine/          # 5-regime trend detection + calibrated BUY/SELL/HOLD/NO SIGNAL
│   ├── sentiment_engine/       # Yahoo Finance RSS / NewsAPI + FinBERT hook / lexicon_v1
│   ├── ai_agent/
│   │   ├── tools.py            # 10 verified backend analytical tools
│   │   └── agent.py            # Intent detector + optional Gemini/OpenAI synthesis
│   ├── notification_engine/    # Price alert evaluation + optional FCM push
│   ├── websocket/manager.py    # /ws/market and /ws/alerts broadcasters
│   └── tests/test_backend.py   # Unit & integration pytest suite
└── mobile/                     # Flutter 3.50 / Dart 3.14 Android app
    └── lib/
        ├── main.dart           # 5-tab dark terminal shell
        ├── core/               # Theme & formatters
        ├── services/           # REST + WebSocket client (zero hardcoded secrets)
        ├── providers/          # AppState ChangeNotifier
        ├── widgets/            # Candlestick/RSI/MACD charts, Markdown, probability bars
        └── screens/            # Home, Markets & Scanner, AI Analyst, Watchlist, Profile, Asset Detail
```

---

## Backend Setup & Deployment

### Option A: Docker Compose (PostgreSQL 16 + Redis 7 + FastAPI)
```bash
cp backend/.env.example backend/.env
# Edit backend/.env to set JWT_SECRET_KEY and any optional API keys
docker compose up --build -d
```
API docs are available at `http://<your-host>:8000/docs`.

### Option B: Local Python (SQLite + in-memory cache fallback)
```bash
cd backend
python3 -m pip install -r requirements.txt
cp .env.example .env
python3 -m ml_engine.trainer      # Optional: retrain on fresh historical data
uvicorn main:app --host 0.0.0.0 --port 8000
```

### API Keys (All Optional — Backend-Only!)
Never put private keys in Flutter source code. Set them only in `backend/.env`:
- **Crypto (no key required):** `binance_public` (`https://data-api.binance.vision`) provides real-time quotes and OHLCV candles out of the box.
- **India NSE/BSE:** `UPSTOX_ACCESS_TOKEN` or `KITE_API_KEY` + `KITE_ACCESS_TOKEN` (otherwise uses clearly labeled delayed public Yahoo feed).
- **US Equities:** `ALPACA_API_KEY` + `ALPACA_SECRET_KEY` (otherwise delayed public Yahoo feed).
- **Forex / Multi-market:** `TWELVE_DATA_API_KEY` (otherwise delayed public Yahoo feed).
- **LLM AI Analyst:** Set `LLM_PROVIDER=gemini` with `GEMINI_API_KEY`, or `LLM_PROVIDER=openai` with `OPENAI_API_KEY`. When unset, the **grounded tool-calling orchestrator** still executes every backend tool and returns structured Markdown analysis with zero fabricated numbers.
- **News & FinBERT:** Yahoo Finance RSS works with no key. Optionally add `NEWS_API_KEY` and set `ENABLE_FINBERT=true` (requires `transformers`).
- **Remote Push (FCM):** Set `FIREBASE_CREDENTIALS_PATH` to your Firebase Admin SDK service-account JSON.

---

## Real ML Training & Honest Validation Metrics

Trained on **3,780 verified 1-hour OHLCV samples** (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `BNBUSDT`) from `data-api.binance.vision`, split chronologically with zero future leakage (`RobustScaler` fit only on training splits) and walk-forward tested:

| Model | Version | Val Accuracy | Macro F1 | Walk-Forward Mean Acc | Directional Hit Rate |
|---|---|---|---|---|---|
| **XGBoost** | `xgboost_v20261229_0804` | 30.95% | 0.2865 | 37.79% | 42.02% |
| **Random Forest** | `rf_v20261229_0804` | 33.20% | 0.3093 | 35.24% | 43.30% |
| **LSTM (PyTorch)** | `lstm_v20261229_0804` | 33.24% | 0.3064 | — | 50.85% (MAE 1.30%) |

> Out-of-sample short-horizon financial forecasting is inherently noisy; TradeMind AI surfaces real validation metrics honestly and never claims guaranteed profitability.

---

## Testing Results

- **Backend (`pytest`):** `9 passed` — candle validation, market hours, all 15 technical indicators, zero ML future-leakage verification, trend/signal calibration, risk & position sizing math, trained model inference probability sums, AI agent intent extraction, FastAPI REST/JWT/watchlist/alerts/WebSocket integration.
- **Live smoke test:** `22 / 22` assets fetched across India NSE/BSE, US NASDAQ/NYSE, Crypto, and Forex; real signal generation and tool-calling AI Analyst verified.
- **Flutter:** `flutter analyze` → `No issues found!`; `flutter test` → `All tests passed!`.
- **Android Build:** `flutter build apk --release` → succeeded (`app-release.apk`, 54.4 MB, APK v2 signature verified).

---

## Known Limitations & Required External Credentials
1. **No hosted backend URL is bundled inside the APK.** Deploy `backend/` (Docker, Cloud Run, Railway, Render, or a VPS with HTTPS) and configure its URL in the app under **Profile → Backend & API Connection**.
2. **Real-time NSE/BSE & US equity quotes** require broker subscriptions (`Upstox`, `Zerodha Kite Connect`, `Alpaca`, or `Twelve Data`). Without them, the app displays delayed public Yahoo feeds clearly tagged `DELAYED`.
3. **Production Play Store signing & Firebase FCM** require your own Android upload keystore and `google-services.json` / Firebase service-account credentials.
4. **HTTPS in production:** `usesCleartextTraffic="true"` is enabled strictly to allow local LAN testing (`http://10.0.2.2:8000`); switch to HTTPS and tighten Android Network Security Config for production release.
5. **Disclaimer:** All analysis, signals, ML probabilities, and position sizing calculations are for educational/analytical purposes only and do not constitute financial advice.
