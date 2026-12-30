"""TradeMind AI FastAPI backend entry point."""

import asyncio
import json
import logging
import time
from collections import defaultdict
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routes import router as api_router
from config import get_settings
from database.db import init_db
from prediction_engine.engine import prediction_engine
from websocket.manager import market_broadcast_loop, ws_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("trademind")

settings = get_settings()
_stop_event = asyncio.Event()
_bg_task: asyncio.Task | None = None

# Lightweight per-IP sliding-window rate limiter
_rate_buckets: dict[str, list[float]] = defaultdict(list)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _bg_task
    logger.info("Initializing TradeMind AI database & ML artifacts...")
    init_db()
    prediction_engine.reload()
    logger.info("ML ready: %s", prediction_engine.is_ready())
    _stop_event.clear()
    _bg_task = asyncio.create_task(market_broadcast_loop(_stop_event))
    yield
    _stop_event.set()
    if _bg_task:
        _bg_task.cancel()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Live Multi-Market AI Trading Analysis Backend (FastAPI + PostgreSQL/SQLite + Redis + XGBoost/LSTM/RF + Tool-Grounded AI Analyst).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    if request.url.path in ("/", "/health", "/docs", "/openapi.json"):
        return await call_next(request)
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    window = _rate_buckets[ip]
    # Keep timestamps within last 60s
    _rate_buckets[ip] = [t for t in window if now - t < 60.0]
    if len(_rate_buckets[ip]) >= settings.rate_limit_per_minute:
        return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Please slow down."})
    _rate_buckets[ip].append(now)
    return await call_next(request)


from pathlib import Path as _Path
if not (_Path(__file__).resolve().parent.parent / "mobile" / "build" / "web" / "index.html").is_file():
    @app.get("/")
    def root():
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "status": "/system/status",
        }


@app.get("/health")
def health():
    return {"status": "ok", "ml_ready": prediction_engine.is_ready()}


app.include_router(api_router)


@app.websocket("/ws/market")
async def websocket_market(ws: WebSocket):
    await ws_manager.connect_market(ws)
    try:
        await ws.send_text(json.dumps({"type": "connected", "message": "Subscribed to TradeMind AI live market stream"}))
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
                if msg.get("action") == "subscribe" and isinstance(msg.get("symbols"), list):
                    ws_manager.update_subscriptions(ws, set(str(s) for s in msg["symbols"]))
                    await ws.send_text(json.dumps({"type": "subscribed", "symbols": list(ws_manager.market_clients[ws])}))
            except Exception:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect_market(ws)


@app.websocket("/ws/alerts")
async def websocket_alerts(ws: WebSocket):
    await ws_manager.connect_alerts(ws)
    try:
        await ws.send_text(json.dumps({"type": "connected", "channel": "alerts"}))
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect_alerts(ws)


# Optional same-origin Flutter Web preview mount (does not affect Android APK or API routes)
from pathlib import Path
from fastapi.staticfiles import StaticFiles

_WEB_BUILD_DIR = Path(__file__).resolve().parent.parent / "mobile" / "build" / "web"
if _WEB_BUILD_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(_WEB_BUILD_DIR), html=True), name="web_preview")
