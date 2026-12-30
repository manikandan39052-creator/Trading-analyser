"""SQLAlchemy 2.0 ORM models for all TradeMind AI database tables."""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    full_name = Column(String(120), nullable=False, default="Trader")
    password_hash = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    preferred_market = Column(String(32), default="CRYPTO", nullable=False)
    default_timeframe = Column(String(16), default="1h", nullable=False)
    theme_mode = Column(String(32), default="terminal_dark", nullable=False)
    refresh_interval_sec = Column(Integer, default=15, nullable=False)
    chat_style = Column(String(32), default="balanced", nullable=False)
    notification_prefs = Column(
        JSON,
        default=lambda: {
            "price_alerts": True,
            "trend_changes": True,
            "new_signals": True,
            "momentum_alerts": True,
            "volatility_alerts": True,
            "connection_failures": True,
        },
        nullable=False,
    )
    fcm_token = Column(String(512), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    watchlists = relationship("Watchlist", back_populates="user", cascade="all, delete-orphan")
    chat_sessions = relationship("ChatSession", back_populates="user", cascade="all, delete-orphan")
    alerts = relationship("AlertHistory", back_populates="user", cascade="all, delete-orphan")


class MarketAsset(Base):
    __tablename__ = "market_assets"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(32), unique=True, index=True, nullable=False)
    display_name = Column(String(120), nullable=False)
    market = Column(String(24), index=True, nullable=False)  # INDIA | US | CRYPTO | FOREX
    exchange = Column(String(32), nullable=False)  # NSE | BSE | NASDAQ | NYSE | BINANCE | FX
    asset_type = Column(String(24), nullable=False, default="STOCK")  # INDEX | STOCK | CRYPTO | FOREX
    currency = Column(String(12), nullable=False, default="USD")
    binance_symbol = Column(String(32), nullable=True)
    yahoo_symbol = Column(String(32), nullable=True)
    twelve_data_symbol = Column(String(32), nullable=True)
    alpaca_symbol = Column(String(32), nullable=True)
    upstox_instrument_key = Column(String(64), nullable=True)
    kite_symbol = Column(String(64), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class MarketCandle(Base):
    __tablename__ = "market_candles"
    __table_args__ = (
        UniqueConstraint("symbol", "interval", "open_time", name="uq_candle_symbol_interval_time"),
        Index("ix_candles_lookup", "symbol", "interval", "open_time"),
    )

    id = Column(Integer, primary_key=True)
    symbol = Column(String(32), index=True, nullable=False)
    interval = Column(String(16), nullable=False)
    open_time = Column(DateTime(timezone=True), nullable=False)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False, default=0.0)
    provider = Column(String(48), nullable=False, default="unknown")
    feed_type = Column(String(32), nullable=False, default="delayed")  # realtime | delayed | demo
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class TechnicalIndicator(Base):
    __tablename__ = "technical_indicators"
    __table_args__ = (
        Index("ix_ta_symbol_interval_ts", "symbol", "interval", "calculated_at"),
    )

    id = Column(Integer, primary_key=True)
    symbol = Column(String(32), index=True, nullable=False)
    interval = Column(String(16), nullable=False)
    calculated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    price = Column(Float, nullable=False)
    rsi_14 = Column(Float, nullable=True)
    macd = Column(Float, nullable=True)
    macd_signal = Column(Float, nullable=True)
    macd_hist = Column(Float, nullable=True)
    ema_9 = Column(Float, nullable=True)
    ema_20 = Column(Float, nullable=True)
    ema_50 = Column(Float, nullable=True)
    ema_200 = Column(Float, nullable=True)
    sma_20 = Column(Float, nullable=True)
    sma_50 = Column(Float, nullable=True)
    sma_200 = Column(Float, nullable=True)
    bb_upper = Column(Float, nullable=True)
    bb_middle = Column(Float, nullable=True)
    bb_lower = Column(Float, nullable=True)
    atr_14 = Column(Float, nullable=True)
    vwap = Column(Float, nullable=True)
    obv = Column(Float, nullable=True)
    volatility = Column(Float, nullable=True)
    momentum = Column(Float, nullable=True)
    support_levels = Column(JSON, nullable=True)
    resistance_levels = Column(JSON, nullable=True)


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id = Column(Integer, primary_key=True)
    model_name = Column(String(64), index=True, nullable=False)  # xgboost | lstm | random_forest
    version = Column(String(64), unique=True, nullable=False)
    trained_on_symbols = Column(JSON, nullable=False, default=list)
    interval = Column(String(16), nullable=False, default="1h")
    horizon_bars = Column(Integer, nullable=False, default=6)
    samples_count = Column(Integer, nullable=False, default=0)
    accuracy = Column(Float, nullable=True)
    macro_f1 = Column(Float, nullable=True)
    log_loss = Column(Float, nullable=True)
    directional_hit_rate = Column(Float, nullable=True)
    walk_forward_folds = Column(Integer, nullable=False, default=0)
    metrics_json = Column(JSON, nullable=True)
    artifact_path = Column(String(512), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    trained_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ModelPrediction(Base):
    __tablename__ = "model_predictions"
    __table_args__ = (
        Index("ix_pred_symbol_time", "symbol", "interval", "predicted_at"),
    )

    id = Column(Integer, primary_key=True)
    symbol = Column(String(32), index=True, nullable=False)
    interval = Column(String(16), nullable=False)
    model_name = Column(String(64), nullable=False)
    model_version = Column(String(64), nullable=False)
    prob_up = Column(Float, nullable=False)
    prob_down = Column(Float, nullable=False)
    prob_sideways = Column(Float, nullable=False)
    expected_return_pct = Column(Float, nullable=True)
    horizon_label = Column(String(32), nullable=False)
    predicted_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class TradingSignal(Base):
    __tablename__ = "trading_signals"
    __table_args__ = (
        Index("ix_signal_symbol_time", "symbol", "generated_at"),
    )

    id = Column(Integer, primary_key=True)
    symbol = Column(String(32), index=True, nullable=False)
    interval = Column(String(16), nullable=False)
    signal_type = Column(String(24), nullable=False)  # BUY | SELL | HOLD | NO SIGNAL
    trend = Column(String(32), nullable=False)
    price = Column(Float, nullable=False)
    calibrated_confidence = Column(Float, nullable=False)
    risk_level = Column(String(24), nullable=False)  # LOW | MEDIUM | HIGH | EXTREME
    prob_up = Column(Float, nullable=True)
    prob_down = Column(Float, nullable=True)
    prob_sideways = Column(Float, nullable=True)
    supporting_indicators = Column(JSON, nullable=False, default=list)
    invalidation_condition = Column(Text, nullable=True)
    explanation = Column(Text, nullable=False)
    data_provider = Column(String(48), nullable=False, default="unknown")
    feed_type = Column(String(32), nullable=False, default="delayed")
    expires_at = Column(DateTime(timezone=True), nullable=True)
    generated_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class MarketNews(Base):
    __tablename__ = "market_news"

    id = Column(Integer, primary_key=True)
    headline = Column(String(512), nullable=False)
    summary = Column(Text, nullable=True)
    source = Column(String(120), nullable=False)
    url = Column(String(1024), unique=True, nullable=False)
    sentiment = Column(String(24), nullable=False)  # Positive | Negative | Neutral
    sentiment_score = Column(Float, nullable=False, default=0.0)
    sentiment_model = Column(String(64), nullable=False, default="lexicon_v1")
    relevant_assets = Column(JSON, nullable=False, default=list)
    published_at = Column(DateTime(timezone=True), nullable=True)
    fetched_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Watchlist(Base):
    __tablename__ = "watchlists"
    __table_args__ = (
        UniqueConstraint("user_id", "symbol", name="uq_user_watchlist_symbol"),
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    notes = Column(String(255), nullable=True)
    added_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="watchlists")


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String(200), nullable=False, default="New AI Analysis")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="chat_sessions")
    messages = relationship("ChatMessage", back_populates="session", cascade="all, delete-orphan")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True)
    session_id = Column(String(64), ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(24), nullable=False)  # user | assistant | tool
    content = Column(Text, nullable=False)
    tools_used = Column(JSON, nullable=True)
    data_freshness = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    session = relationship("ChatSession", back_populates="messages")


class AlertHistory(Base):
    __tablename__ = "alert_history"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    symbol = Column(String(32), nullable=False, index=True)
    alert_type = Column(String(48), nullable=False)  # PRICE_ABOVE | PRICE_BELOW | TREND_CHANGE | SIGNAL | VOLATILITY | CONNECTION
    target_value = Column(Float, nullable=True)
    message = Column(Text, nullable=False)
    is_triggered = Column(Boolean, default=False, nullable=False)
    is_read = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    triggered_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User", back_populates="alerts")
