"""
Trading Noobs Backend - Database Models
"""
from sqlalchemy import (
    Column, Integer, String, Text, Boolean, DateTime, Date,
    ForeignKey, ForeignKeyConstraint, Numeric, JSON, Enum as SQLEnum, Index,
    UniqueConstraint, CheckConstraint, text
)
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, relationship
from sqlalchemy.sql import func
from sqlalchemy.types import TypeDecorator
from decimal import Decimal
from database import Base
import enum
import uuid




class StrategyStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    ARCHIVED = "ARCHIVED"


class PositionDirection(str, enum.Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class PositionStatus(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class BatchType(str, enum.Enum):
    ENTRY = "ENTRY"  # 加仓
    EXIT = "EXIT"    # 减仓


class AssetCoreType(str, enum.Enum):
    STOCK = "STOCK"
    BOND = "BOND"
    FUND = "FUND"
    COMMODITY = "COMMODITY"
    FX = "FX"
    DERIVATIVE = "DERIVATIVE"
    CRYPTO = "CRYPTO"


class AssetMarket(str, enum.Enum):
    US = "US"
    HK = "HK"
    A_SHARE = "A_SHARE"
    CN_OTC = "CN_OTC"
    FOREX = "FOREX"
    COMMODITY_FUT = "COMMODITY_FUT"
    UK = "UK"
    CRYPTO = "CRYPTO"


class AssetCurrency(str, enum.Enum):
    USD = "USD"
    HKD = "HKD"
    CNY = "CNY"
    EUR = "EUR"
    GBP = "GBP"


class AssetRiskLevel(str, enum.Enum):
    CONSERVATIVE = "CONSERVATIVE"
    MODERATE = "MODERATE"
    GROWTH = "GROWTH"
    AGGRESSIVE = "AGGRESSIVE"
    HEDGE = "HEDGE"


class TradeInstrumentType(str, enum.Enum):
    SPOT = "SPOT"
    EQUITY_OPTION = "EQUITY_OPTION"


class TradingPositionStatus(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    VOID = "VOID"
    ARCHIVED = "ARCHIVED"
    ERROR = "ERROR"


class TradingPositionSide(str, enum.Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class PositionEventType(str, enum.Enum):
    OPEN = "OPEN"
    ADD = "ADD"
    REDUCE = "REDUCE"
    CLOSE = "CLOSE"
    DIVIDEND = "DIVIDEND"
    FEE = "FEE"
    CASH_ADJUSTMENT = "CASH_ADJUSTMENT"
    STOCK_SPLIT = "STOCK_SPLIT"
    TRANSFER_IN = "TRANSFER_IN"
    TRANSFER_OUT = "TRANSFER_OUT"
    OPTION_EXERCISE = "OPTION_EXERCISE"
    OPTION_ASSIGNMENT = "OPTION_ASSIGNMENT"
    OPTION_EXPIRY = "OPTION_EXPIRY"
    REVERSAL = "REVERSAL"
    MANUAL_ADJUSTMENT = "MANUAL_ADJUSTMENT"


class AccountLedgerEntryType(str, enum.Enum):
    DEPOSIT = "DEPOSIT"
    WITHDRAWAL = "WITHDRAWAL"
    DIVIDEND = "DIVIDEND"
    FEE = "FEE"
    CASH_ADJUSTMENT = "CASH_ADJUSTMENT"
    REALIZED_PNL = "REALIZED_PNL"


class LedgerPostingKind(str, enum.Enum):
    OPENING_BALANCE = "OPENING_BALANCE"
    DEPOSIT = "DEPOSIT"
    WITHDRAWAL = "WITHDRAWAL"
    INTEREST = "INTEREST"
    ACCOUNT_FEE = "ACCOUNT_FEE"
    CASH_DIVIDEND_RECEIVED = "CASH_DIVIDEND_RECEIVED"
    CASH_DIVIDEND_PAID_IN_LIEU = "CASH_DIVIDEND_PAID_IN_LIEU"
    REALIZED_GROSS = "REALIZED_GROSS"
    TRADE_FEE = "TRADE_FEE"
    COMPENSATING_REVERSAL = "COMPENSATING_REVERSAL"
    LEGACY_UNRESOLVED = "LEGACY_UNRESOLVED"


class AccountingHealth(str, enum.Enum):
    HEALTHY = "ACCOUNTING_HEALTHY"
    RECONCILIATION_REQUIRED = "ACCOUNTING_RECONCILIATION_REQUIRED"


class TradeSourceState(str, enum.Enum):
    CLEAN = "CLEAN"
    MANUAL = "MANUAL"
    SOURCE_BOUND = "SOURCE_BOUND"


class ImportAdapterKind(str, enum.Enum):
    GENERIC_BOOTSTRAP = "GENERIC_BOOTSTRAP"
    IBKR_FLEX_XML_V1 = "IBKR_FLEX_XML_V1"


class ImportSessionStatus(str, enum.Enum):
    UPLOADING = "UPLOADING"
    PREVIEW_READY = "PREVIEW_READY"
    CONFIRMING = "CONFIRMING"
    COMPLETED = "COMPLETED"
    COMPLETED_NOOP = "COMPLETED_NOOP"
    CONFLICTED = "CONFLICTED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"


class SourceHealth(str, enum.Enum):
    HEALTHY = "HEALTHY"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"
    SOURCE_DIVERGED = "SOURCE_DIVERGED"


class SourceCompleteness(str, enum.Enum):
    CURRENT = "CURRENT"
    PENDING_IMPORT = "PENDING_IMPORT"


class SourceObservationKind(str, enum.Enum):
    TRADE = "TRADE"
    CORRECTION = "CORRECTION"
    CANCEL_BUST = "CANCEL_BUST"


class ExternalExecutionDisposition(str, enum.Enum):
    ACTIVE = "ACTIVE"
    ACCEPTED_TOMBSTONE = "ACCEPTED_TOMBSTONE"


class SourceReconciliationState(str, enum.Enum):
    OPEN = "OPEN"
    RESOLVING = "RESOLVING"
    DIVERGED_REJECTED = "DIVERGED_REJECTED"
    RESOLVED_APPLIED = "RESOLVED_APPLIED"
    RESOLVED_SUPERSEDED_BY_LATER_AUTHORITY = (
        "RESOLVED_SUPERSEDED_BY_LATER_AUTHORITY"
    )


class JobRunStatus(str, enum.Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    RETRYING = "RETRYING"
    CANCELLED = "CANCELLED"


class JobRunEventType(str, enum.Enum):
    STATUS_CHANGED = "STATUS_CHANGED"
    ATTEMPT_STARTED = "ATTEMPT_STARTED"
    ATTEMPT_FAILED = "ATTEMPT_FAILED"
    RETRY_SCHEDULED = "RETRY_SCHEDULED"
    LOG = "LOG"
    CANCELLED = "CANCELLED"


class BusinessLockStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    RELEASED = "RELEASED"
    EXPIRED = "EXPIRED"


class OutboxEventStatus(str, enum.Enum):
    PENDING = "PENDING"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"
    DISCARDED = "DISCARDED"


class AssetMetadata(Base):
    """标的元数据表 - 存储资产的多维属性"""
    __tablename__ = "asset_metadata"
    
    symbol = Column(String(50), primary_key=True, index=True) # Uppercase identifier
    name = Column(String(100), nullable=True)
    
    core_type = Column(SQLEnum(AssetCoreType), nullable=True)
    market = Column(SQLEnum(AssetMarket), nullable=True)
    currency = Column(SQLEnum(AssetCurrency), nullable=True)
    
    sector = Column(String(100), nullable=True)    # 行业/主题
    risk_level = Column(SQLEnum(AssetRiskLevel), nullable=True)
    instrument = Column(String(50), nullable=True)  # 具量化工具, 如 "Spot", "ETF", "Future"
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class AssetMaster(Base):
    __tablename__ = "asset_master"

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    canonical_code = Column(String(100), unique=True, index=True, nullable=False)
    display_symbol = Column(String(50), nullable=False)
    name = Column(String(150), nullable=False)
    asset_type = Column(String(50), nullable=False)
    quote_currency = Column(String(10), nullable=True)
    country_code = Column(String(10), nullable=True)
    status = Column(String(20), nullable=False, default="ACTIVE")
    sector = Column(String(100), nullable=True)
    industry = Column(String(100), nullable=True)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    instruments = relationship("TradeInstrument", back_populates="asset", cascade="all, delete-orphan")
    provider_symbol_mappings = relationship(
        "ProviderSymbolMapping",
        back_populates="asset",
        cascade="all, delete-orphan",
    )
    latest_market_quotes = relationship(
        "LatestMarketQuote",
        back_populates="asset",
        cascade="all, delete-orphan",
    )
    daily_price_bars = relationship(
        "PriceBarDaily",
        back_populates="asset",
        cascade="all, delete-orphan",
    )
    market_data_watermarks = relationship(
        "MarketDataWatermark",
        back_populates="asset",
        cascade="all, delete-orphan",
    )


class TradeInstrument(Base):
    __tablename__ = "trade_instruments"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "instrument_type",
            "contract_symbol",
            name="uq_trade_instrument_journal_identity",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    asset_id = Column(Integer, ForeignKey("asset_master.id"), nullable=False)
    instrument_type = Column(SQLEnum(TradeInstrumentType), nullable=False, default=TradeInstrumentType.SPOT)
    display_name = Column(String(150), nullable=False)
    contract_symbol = Column(String(100), nullable=False)
    option_type = Column(String(20), nullable=True)
    strike_price = Column(Numeric(20, 8), nullable=True)
    expiration_date = Column(Date, nullable=True)
    multiplier = Column(Numeric(20, 8), nullable=True)
    settlement_type = Column(String(20), nullable=True)
    status = Column(String(20), nullable=False, default="ACTIVE")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    asset = relationship("AssetMaster", back_populates="instruments")
    positions = relationship("TradingPosition", back_populates="instrument")
    provider_symbol_mappings = relationship(
        "ProviderSymbolMapping",
        back_populates="instrument",
        cascade="all, delete-orphan",
    )


class ProviderSymbolMapping(Base):
    """Provider-specific symbol for an asset or a concrete trade instrument."""

    __tablename__ = "provider_symbol_mappings"

    id = Column(Integer, primary_key=True)
    asset_id = Column(Integer, ForeignKey("asset_master.id", ondelete="CASCADE"), nullable=False)
    instrument_id = Column(Integer, ForeignKey("trade_instruments.id", ondelete="CASCADE"), nullable=True)
    provider_key = Column(String(50), nullable=False)
    provider_symbol = Column(String(150), nullable=False)
    provider_market = Column(String(50), nullable=False)
    capabilities_json = Column(JSON, nullable=False, default=list)
    quality_status = Column(String(30), nullable=False, default="ACTIVE")
    first_seen_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    last_verified_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    asset = relationship("AssetMaster", back_populates="provider_symbol_mappings")
    instrument = relationship("TradeInstrument", back_populates="provider_symbol_mappings")

    __table_args__ = (
        UniqueConstraint(
            "provider_key",
            "provider_market",
            "provider_symbol",
            name="uq_provider_symbol_mappings_provider_symbol",
        ),
        Index(
            "uq_provider_symbol_mappings_asset_provider_market",
            "asset_id",
            "provider_key",
            "provider_market",
            unique=True,
            sqlite_where=instrument_id.is_(None),
            postgresql_where=instrument_id.is_(None),
        ),
        Index(
            "uq_provider_symbol_mappings_instrument_provider_market",
            "instrument_id",
            "provider_key",
            "provider_market",
            unique=True,
            sqlite_where=instrument_id.is_not(None),
            postgresql_where=instrument_id.is_not(None),
        ),
        Index(
            "ix_provider_symbol_mappings_quality_verified",
            "quality_status",
            "last_verified_at",
        ),
    )


class LatestMarketQuote(Base):
    """Last known good quote per asset and provider, not an unbounded tick history."""

    __tablename__ = "latest_market_quotes"
    __table_args__ = (
        UniqueConstraint("asset_id", "provider", name="uq_latest_market_quotes_asset_provider"),
        Index("ix_latest_market_quotes_asset_received", "asset_id", "received_at"),
        Index("ix_latest_market_quotes_provider_received", "provider", "received_at"),
    )

    id = Column(Integer, primary_key=True)
    asset_id = Column(Integer, ForeignKey("asset_master.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(50), nullable=False)
    price = Column(Numeric(20, 8), nullable=False)
    previous_close = Column(Numeric(20, 8), nullable=True)
    open_price = Column(Numeric(20, 8), nullable=True)
    high_price = Column(Numeric(20, 8), nullable=True)
    low_price = Column(Numeric(20, 8), nullable=True)
    volume = Column(Numeric(30, 8), nullable=True)
    change_amount = Column(Numeric(20, 8), nullable=True)
    change_percent = Column(Numeric(20, 8), nullable=True)
    currency = Column(String(10), nullable=True)
    market_time = Column(DateTime(timezone=True), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=False)
    quality_status = Column(String(30), nullable=False, default="GOOD")
    raw_payload = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    asset = relationship("AssetMaster", back_populates="latest_market_quotes")


class PriceBarDaily(Base):
    """Durable daily OHLCV bar, versioned by provider and adjustment mode."""

    __tablename__ = "price_bars_daily"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "trading_date",
            "provider",
            "adjustment_mode",
            name="uq_price_bars_daily_asset_date_provider_adjustment",
        ),
        Index("ix_price_bars_daily_asset_date", "asset_id", "trading_date"),
        Index("ix_price_bars_daily_provider_date", "provider", "trading_date"),
    )

    id = Column(Integer, primary_key=True)
    asset_id = Column(Integer, ForeignKey("asset_master.id", ondelete="CASCADE"), nullable=False)
    trading_date = Column(Date, nullable=False)
    provider = Column(String(50), nullable=False)
    adjustment_mode = Column(String(20), nullable=False, default="RAW")
    open_price = Column(Numeric(20, 8), nullable=False)
    high_price = Column(Numeric(20, 8), nullable=False)
    low_price = Column(Numeric(20, 8), nullable=False)
    close_price = Column(Numeric(20, 8), nullable=False)
    adjusted_close = Column(Numeric(20, 8), nullable=True)
    volume = Column(Numeric(30, 8), nullable=True)
    currency = Column(String(10), nullable=True)
    received_at = Column(DateTime(timezone=True), nullable=False)
    quality_status = Column(String(30), nullable=False, default="GOOD")
    raw_payload = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    asset = relationship("AssetMaster", back_populates="daily_price_bars")


class MarketDataWatermark(Base):
    """Compact coverage boundary for one asset, provider, and data type."""

    __tablename__ = "market_data_watermarks"
    __table_args__ = (
        UniqueConstraint(
            "asset_id",
            "data_type",
            "provider",
            name="uq_market_data_watermarks_asset_type_provider",
        ),
        Index(
            "ix_market_data_watermarks_provider_type_covered",
            "provider",
            "data_type",
            "covered_to",
        ),
        Index("ix_market_data_watermarks_last_success", "last_success_at"),
    )

    id = Column(Integer, primary_key=True)
    asset_id = Column(Integer, ForeignKey("asset_master.id", ondelete="CASCADE"), nullable=False)
    data_type = Column(String(40), nullable=False)
    provider = Column(String(50), nullable=False)
    covered_from = Column(Date, nullable=True)
    covered_to = Column(Date, nullable=True)
    last_success_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    asset = relationship("AssetMaster", back_populates="market_data_watermarks")


class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    email = Column(String(255), unique=True, index=True, nullable=False)
    email_normalized = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    status = Column(String(20), default="ACTIVE", nullable=False)
    is_active = Column(Boolean, default=True)
    role = Column(String, default="user")  # user, admin
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    locale = Column(String(20), nullable=True)
    timezone = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    strategies = relationship("Strategy", back_populates="user")
    settings = relationship("UserSettings", back_populates="user", uselist=False)
    daily_summaries = relationship("DailySummary", back_populates="user")
    weekly_reports = relationship("WeeklyReport", back_populates="user")
    trading_accounts = relationship("TradingAccount", back_populates="user")
    positions = relationship("Position", back_populates="user")
    daily_snapshots = relationship("DailySnapshot", back_populates="user")
    journal_entries = relationship("JournalEntry", back_populates="user")
    ai_summaries = relationship("AISummary", back_populates="user")
    credentials = relationship("UserCredential", back_populates="user", uselist=False)
    sessions = relationship("UserSession", back_populates="user")
    identities = relationship("UserIdentity", back_populates="user")
    auth_tokens = relationship("AuthToken", back_populates="user")
    truth_positions = relationship("TradingPosition", back_populates="user")
    position_events_v2 = relationship(
        "PositionEvent",
        back_populates="user",
        foreign_keys="PositionEvent.user_id",
    )
    account_ledger_entries = relationship("AccountLedgerEntry", back_populates="user")


class UserCredential(Base):
    __tablename__ = "user_credentials"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    password_updated_at = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="credentials")


class UserSession(Base):
    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(20), nullable=False, default="ACTIVE")
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(512), nullable=True)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="sessions")
    auth_tokens = relationship("AuthToken", back_populates="session")


class UserIdentity(Base):
    __tablename__ = "user_identities"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    provider = Column(String(50), nullable=False)
    provider_user_id = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="identities")

    __table_args__ = (
        UniqueConstraint("provider", "provider_user_id", name="uq_user_identities_provider_user"),
    )


class AuthToken(Base):
    __tablename__ = "auth_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    session_id = Column(Integer, ForeignKey("user_sessions.id"), nullable=False)
    token_jti = Column(String(64), unique=True, index=True, nullable=False)
    token_type = Column(String(20), nullable=False, default="bearer")
    issued_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="auth_tokens")
    session = relationship("UserSession", back_populates="auth_tokens")


class Invitation(Base):
    __tablename__ = "invitations"

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    code_hash = Column(String(64), unique=True, index=True, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    redeemed_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    revoked_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    redeemed_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class SecurityAuditEvent(Base):
    __tablename__ = "security_audit_events"

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    event_type = Column(String(80), nullable=False, index=True)
    outcome = Column(String(20), nullable=False)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    subject_type = Column(String(50), nullable=True)
    subject_public_id = Column(String(100), nullable=True)
    ip_address = Column(String(64), nullable=True)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AuthRateLimitBucket(Base):
    __tablename__ = "auth_rate_limit_buckets"

    id = Column(Integer, primary_key=True, index=True)
    action = Column(String(40), nullable=False)
    dimension = Column(String(20), nullable=False)
    key_hash = Column(String(64), nullable=False)
    window_started_at = Column(DateTime(timezone=True), nullable=False)
    attempt_count = Column(Integer, nullable=False, default=0)
    blocked_until = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint(
            "action",
            "dimension",
            "key_hash",
            name="uq_auth_rate_limit_bucket_dimension",
        ),
    )




class Strategy(Base):
    __tablename__ = "strategies"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)  # Markdown
    entry_rules = Column(Text, nullable=True)
    exit_rules = Column(Text, nullable=True)
    risk_rules = Column(Text, nullable=True)
    symbols = Column(JSON, default=list)  # List of symbols
    status = Column(SQLEnum(StrategyStatus), default=StrategyStatus.ACTIVE)
    
    # Phase 1: Pre-Trade Checklist
    checklist_items = Column(JSON, default=list)  # [{"id": 1, "label": "成交量确认", "category": "entry", "required": True}, ...]
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="strategies")


class DailySummary(Base):
    __tablename__ = "daily_summaries"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    date = Column(Date, nullable=False, index=True)
    market_mood = Column(String(50), nullable=True)
    personal_mood = Column(String(50), nullable=True)
    summary = Column(Text, nullable=True)  # Markdown
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="daily_summaries")


class JournalEntry(Base):
    """用户随笔 - 每天最多5条，每条最多500字"""
    __tablename__ = "journal_entries"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    date = Column(Date, nullable=False, index=True)
    content = Column(String(500), nullable=False)  # 限制500字
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="journal_entries")
    
    __table_args__ = (
        Index('idx_journal_user_date', 'user_id', 'date'),
    )


class AISummary(Base):
    """AI 每日总结 - 每天最多生成一次"""
    __tablename__ = "ai_summaries"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    date = Column(Date, nullable=False, index=True)
    content = Column(Text, nullable=False)  # Markdown 格式的总结内容
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    user = relationship("User", back_populates="ai_summaries")
    
    __table_args__ = (
        Index('idx_ai_summary_user_date', 'user_id', 'date', unique=True),
    )


class UserSettings(Base):
    __tablename__ = "user_settings"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    
    # Theme
    theme = Column(String(20), default="system")  # light/dark/system
    up_color = Column(String(20), default="GREEN") # GREEN or RED
    display_currency = Column(String(10), default="USD")  # 显示币种: USD/HKD/CNY/EUR/GBP
    
    # Non-secret display/source preferences only. Provider credentials are platform-managed.
    ibkr_host = Column(String(255), nullable=True)
    ibkr_port = Column(Integer, nullable=True)
    ibkr_client_id = Column(Integer, nullable=True)
    ibkr_flex_start_date = Column(Date, nullable=True)
    binance_market_type = Column(String(20), nullable=True)
    binance_symbols = Column(JSON, nullable=True)
    llm_model = Column(String(100), nullable=True)
    
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="settings")


class WeeklyReport(Base):
    __tablename__ = "weekly_reports"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    week_start = Column(Date, nullable=False, index=True)
    week_end = Column(Date, nullable=False)
    trades_summary = Column(Text, nullable=True)
    munger_evaluation = Column(Text, nullable=True)
    suggestions = Column(Text, nullable=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    user = relationship("User", back_populates="weekly_reports")


class TradingAccount(Base):
    """用户的实盘账户标签"""
    __tablename__ = "trading_accounts"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "user_id",
            name="uq_trading_accounts_owner_graph",
        ),
    )
    
    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    name = Column(String(100), nullable=False)  # 账户名称，如 "IBKR主账户"
    broker = Column(String(50), nullable=False)  # 券商/交易所，如 "IBKR", "Binance"
    account_type = Column(String(50), nullable=True)  # 账户类型，如 "现货", "合约", "保证金"
    currency = Column(String(10), default="USD")  # 账户币种
    initial_balance = Column(Numeric(20, 2), nullable=True)  # 初始资金
    cash_balance = Column(Numeric(20, 2), nullable=True, default=0) # 当前现金余额
    current_balance = Column(Numeric(20, 2), nullable=True, default=0) # 当前净值 (NAV) - Manually Synced
    description = Column(Text, nullable=True)  # 备注
    is_active = Column(Boolean, default=True)  # 是否启用
    accounting_health = Column(
        String(50),
        nullable=False,
        default=AccountingHealth.HEALTHY.value,
    )
    trade_source_state = Column(
        String(20),
        nullable=False,
        default=TradeSourceState.CLEAN.value,
    )
    hard_delete_eligible = Column(Boolean, nullable=False, default=True)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="trading_accounts")
    transactions = relationship("Transaction", back_populates="trading_account", cascade="all, delete-orphan")
    truth_positions = relationship("TradingPosition", back_populates="account")
    ledger_entries = relationship("AccountLedgerEntry", back_populates="account")
    accounting_reconciliation_cases = relationship(
        "AccountingReconciliationCase",
        back_populates="account",
    )
    import_sessions = relationship("ImportSession", back_populates="account")


class ValuationAmount(TypeDecorator):
    """Exact decimals on PostgreSQL and SQLite (which otherwise stores NUMERIC as float)."""
    impl = Numeric(20, 8)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(String(32) if dialect.name == "sqlite" else Numeric(20, 8))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return format(Decimal(value), ".8f") if dialect.name == "sqlite" else value

    def process_result_value(self, value, dialect):
        return Decimal(value) if value is not None else None


class AccountValuationSnapshot(Base):
    """Append-only manual observations; never financial postings or market marks."""
    __tablename__ = "account_valuation_snapshots"
    __table_args__ = (
        UniqueConstraint("id", "account_id", "user_id", name="uq_valuation_owner_graph"),
        UniqueConstraint("revision_of_id", name="uq_valuation_revision"),
        ForeignKeyConstraint(["account_id", "user_id"], ["trading_accounts.id", "trading_accounts.user_id"], name="fk_valuation_account_owner"),
        ForeignKeyConstraint(["revision_of_id", "account_id", "user_id"], ["account_valuation_snapshots.id", "account_valuation_snapshots.account_id", "account_valuation_snapshots.user_id"], name="fk_valuation_revision_owner"),
        CheckConstraint("currency IN ('USD', 'HKD', 'USDT')", name="ck_valuation_currency"),
        CheckConstraint("source = 'MANUAL'", name="ck_valuation_source"),
        CheckConstraint("CAST(amount AS NUMERIC) BETWEEN -999999999999.99999999 AND 999999999999.99999999", name="ck_valuation_amount"),
        CheckConstraint("revision_of_id IS NULL OR length(trim(revision_reason)) > 0", name="ck_valuation_revision_reason"),
        Index("ix_valuation_account_time", "account_id", "as_of", "id"),
    )
    id = Column(Integer, primary_key=True)
    public_id = Column(String(36), nullable=False, unique=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    account_id = Column(Integer, nullable=False)
    amount = Column(ValuationAmount(), nullable=False)
    currency = Column(String(8), nullable=False)
    as_of = Column(DateTime(timezone=True), nullable=False)
    source = Column(String(20), nullable=False, default="MANUAL")
    note = Column(Text, nullable=False, default="")
    revision_of_id = Column(Integer, nullable=True)
    revision_reason = Column(Text, nullable=False, default="")
    request_id = Column(String(100), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


@event.listens_for(Session, "before_flush")
def _protect_valuation_history(session, flush_context, instances):
    for row in session.dirty.union(session.deleted):
        if isinstance(row, AccountValuationSnapshot) and (row in session.deleted or session.is_modified(row, include_collections=False)):
            raise ValueError("Account valuation snapshots are append-only; append a revision")


class PositionResearchLink(Base):
    """Owner-scoped link between a truth position/event and a frozen Finhub research excerpt."""
    __tablename__ = "position_research_links"
    __table_args__ = (
        CheckConstraint("source_system = 'FINHUB'", name="ck_research_link_source_system"),
        CheckConstraint(
            "timing_status IN ('AVAILABLE_BEFORE_TRADE', 'RETROACTIVE', 'UNKNOWN_TIMING')",
            name="ck_research_link_timing_status",
        ),
        Index("ix_research_links_user_position", "user_id", "trading_position_id", "created_at"),
        Index("ix_research_links_user_brief", "user_id", "brief_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), nullable=False, unique=True, index=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    trading_position_id = Column(Integer, ForeignKey("trading_positions.id"), nullable=False, index=True)
    position_event_id = Column(Integer, ForeignKey("position_events.id"), nullable=True, index=True)
    source_system = Column(String(20), nullable=False, default="FINHUB")
    brief_id = Column(String(80), nullable=False)
    brief_date = Column(String(10), nullable=False)
    coverage_date = Column(String(10), nullable=True)
    source_revision = Column(String(64), nullable=True)
    brief_title = Column(String(300), nullable=False)
    archive_url = Column(String(500), nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=True)
    excerpt = Column(Text, nullable=False)
    locator = Column(String(160), nullable=False, default="")
    personal_plan = Column(Text, nullable=False, default="")
    timing_status = Column(String(32), nullable=False, default="UNKNOWN_TIMING")
    is_plan_retroactive = Column(Boolean, nullable=False, default=False)
    target_trade_time = Column(DateTime(timezone=True), nullable=False)
    linked_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class ResearchExecutionCheck(Base):
    """Owner-scoped post-market execution check for a Finhub judgment or discipline (traded or zero-trade)."""
    __tablename__ = "research_execution_checks"
    __table_args__ = (
        CheckConstraint("source_system = 'FINHUB'", name="ck_exec_check_source_system"),
        CheckConstraint("plan_timing IN ('PRE_TRADE', 'POST_HOC')", name="ck_exec_check_plan_timing"),
        CheckConstraint(
            "execution_status IN ('FOLLOWED', 'NO_ACTION_PLANNED', 'DEVIATED', 'ADJUSTED_WITH_REASON', 'MISSED_EXECUTION', 'INSUFFICIENT_EVIDENCE')",
            name="ck_exec_check_execution_status",
        ),
        Index("ix_exec_checks_user_brief", "user_id", "brief_id", "checked_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), nullable=False, unique=True, index=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    source_system = Column(String(20), nullable=False, default="FINHUB")
    brief_id = Column(String(80), nullable=False, index=True)
    brief_date = Column(String(10), nullable=False)
    coverage_date = Column(String(10), nullable=True)
    source_revision = Column(String(64), nullable=True)
    subject_label = Column(String(80), nullable=False, default="")
    excerpt = Column(Text, nullable=False)
    personal_plan = Column(Text, nullable=False, default="")
    plan_timing = Column(String(32), nullable=False, default="POST_HOC")
    execution_status = Column(String(32), nullable=False)
    reflection_note = Column(Text, nullable=False, default="")
    next_improvement = Column(Text, nullable=False, default="")
    linked_position_public_ids = Column(JSON, nullable=False, default=list)
    checked_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class ImportSession(Base):
    __tablename__ = "import_sessions"
    __table_args__ = (
        CheckConstraint(
            "adapter_kind IN ('GENERIC_BOOTSTRAP', 'IBKR_FLEX_XML_V1')",
            name="ck_import_sessions_adapter_kind",
        ),
        CheckConstraint(
            "status IN ('UPLOADING', 'PREVIEW_READY', 'CONFIRMING', "
            "'COMPLETED', 'COMPLETED_NOOP', 'CONFLICTED', 'FAILED', 'EXPIRED')",
            name="ck_import_sessions_status",
        ),
        CheckConstraint(
            "(source_preview_schema_version IS NULL "
            "AND source_preview_digest IS NULL) OR "
            "(source_preview_schema_version > 0 "
            "AND source_preview_digest IS NOT NULL)",
            name="ck_import_sessions_source_preview_digest_pair",
        ),
        Index(
            "ix_import_sessions_owner_account_created",
            "user_id",
            "account_id",
            "created_at",
        ),
        Index(
            "ix_import_sessions_status_expiry",
            "status",
            "expires_at",
        ),
        Index(
            "ix_import_sessions_terminal_cleanup",
            "terminal_at",
            "rows_cleaned_at",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    account_id = Column(Integer, ForeignKey("trading_accounts.id"), nullable=False)
    upload_idempotency_id = Column(
        Integer,
        ForeignKey("idempotency_keys.id"),
        unique=True,
        nullable=False,
    )
    confirm_idempotency_id = Column(
        Integer,
        ForeignKey("idempotency_keys.id"),
        unique=True,
        nullable=True,
    )
    adapter_kind = Column(String(40), nullable=False)
    file_format = Column(String(20), nullable=False)
    file_hash = Column(String(71), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)
    original_filename = Column(String(255), nullable=False)
    media_type = Column(String(150), nullable=True)
    status = Column(String(30), nullable=False)
    total_rows = Column(Integer, nullable=False, default=0)
    valid_rows = Column(Integer, nullable=False, default=0)
    error_rows = Column(Integer, nullable=False, default=0)
    warning_rows = Column(Integer, nullable=False, default=0)
    error_code = Column(String(100), nullable=True)
    error_message = Column(Text, nullable=True)
    response_schema_version = Column(Integer, nullable=False, default=1)
    source_preview_schema_version = Column(Integer, nullable=True)
    source_preview_digest = Column(String(71), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    status_changed_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    terminal_at = Column(DateTime(timezone=True), nullable=True)
    rows_cleaned_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User")
    account = relationship("TradingAccount", back_populates="import_sessions")
    upload_idempotency = relationship(
        "IdempotencyKey",
        foreign_keys=[upload_idempotency_id],
    )
    confirm_idempotency = relationship(
        "IdempotencyKey",
        foreign_keys=[confirm_idempotency_id],
    )
    rows = relationship(
        "ImportRow",
        back_populates="session",
        order_by="ImportRow.row_number",
    )


class ImportRow(Base):
    __tablename__ = "import_rows"
    __table_args__ = (
        UniqueConstraint(
            "session_id",
            "row_number",
            name="uq_import_rows_session_row_number",
        ),
        Index(
            "ix_import_rows_owner_session_row",
            "user_id",
            "session_id",
            "row_number",
        ),
        UniqueConstraint(
            "applied_event_public_id",
            name="uq_import_rows_applied_event",
        ),
        CheckConstraint(
            "(applied_position_public_id IS NULL AND applied_event_public_id IS NULL) "
            "OR (applied_position_public_id IS NOT NULL "
            "AND applied_event_public_id IS NOT NULL)",
            name="ck_import_rows_applied_link_pair",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    session_id = Column(Integer, ForeignKey("import_sessions.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    account_id = Column(Integer, ForeignKey("trading_accounts.id"), nullable=False)
    adapter_kind = Column(String(40), nullable=False)
    file_hash = Column(String(71), nullable=False)
    row_number = Column(Integer, nullable=False)
    raw_values_json = Column(JSON, nullable=False, default=dict)
    normalized_values_json = Column(JSON, nullable=False, default=dict)
    validation_errors_json = Column(JSON, nullable=False, default=list)
    warnings_json = Column(JSON, nullable=False, default=list)
    is_valid = Column(Boolean, nullable=False, default=False)
    applied_position_public_id = Column(String(36), nullable=True)
    applied_event_public_id = Column(String(36), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    session = relationship("ImportSession", back_populates="rows")
    user = relationship("User")
    account = relationship("TradingAccount")


class ImportSourceBinding(Base):
    __tablename__ = "import_source_bindings"
    __table_args__ = (
        UniqueConstraint(
            "account_id",
            name="uq_import_source_bindings_account_lifetime",
        ),
        UniqueConstraint(
            "user_id",
            "adapter_kind",
            "normalized_external_account_ref",
            name="uq_import_source_bindings_owner_external_account",
        ),
        UniqueConstraint(
            "id",
            "user_id",
            "account_id",
            name="uq_import_source_bindings_owner_graph",
        ),
        ForeignKeyConstraint(
            ["account_id", "user_id"],
            ["trading_accounts.id", "trading_accounts.user_id"],
            name="fk_import_source_bindings_account_owner",
        ),
        CheckConstraint(
            "adapter_kind = 'IBKR_FLEX_XML_V1'",
            name="ck_import_source_bindings_adapter",
        ),
        CheckConstraint(
            "source_health IN ('HEALTHY', 'RECONCILIATION_REQUIRED', "
            "'SOURCE_DIVERGED')",
            name="ck_import_source_bindings_health",
        ),
        CheckConstraint(
            "source_completeness IN ('CURRENT', 'PENDING_IMPORT')",
            name="ck_import_source_bindings_completeness",
        ),
        CheckConstraint(
            "source_state_revision >= 0",
            name="ck_import_source_bindings_revision",
        ),
        Index(
            "ix_import_source_bindings_owner_health",
            "user_id",
            "source_health",
            "source_completeness",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    account_id = Column(Integer, ForeignKey("trading_accounts.id"), nullable=False)
    adapter_kind = Column(String(40), nullable=False)
    normalized_external_account_ref = Column(String(255), nullable=False)
    masked_external_account_ref = Column(String(255), nullable=False)
    source_timezone = Column(String(100), nullable=False)
    source_health = Column(String(40), nullable=False, default=SourceHealth.HEALTHY.value)
    source_completeness = Column(
        String(30),
        nullable=False,
        default=SourceCompleteness.CURRENT.value,
    )
    accepted_coverage_start = Column(Date, nullable=True)
    accepted_coverage_through_exclusive = Column(Date, nullable=True)
    source_state_revision = Column(Integer, nullable=False, default=0)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User")
    account = relationship("TradingAccount", foreign_keys=[account_id])


class SourceStatement(Base):
    __tablename__ = "source_statements"
    __table_args__ = (
        UniqueConstraint(
            "binding_id",
            "file_hash",
            name="uq_source_statements_binding_file",
        ),
        UniqueConstraint(
            "id",
            "binding_id",
            name="uq_source_statements_binding_graph",
        ),
        ForeignKeyConstraint(
            ["binding_id", "user_id", "account_id"],
            [
                "import_source_bindings.id",
                "import_source_bindings.user_id",
                "import_source_bindings.account_id",
            ],
            name="fk_source_statements_binding_owner_graph",
        ),
        CheckConstraint(
            "coverage_start < coverage_end_exclusive",
            name="ck_source_statements_coverage",
        ),
        Index(
            "ix_source_statements_binding_generation",
            "binding_id",
            "generation_order_key",
        ),
        Index(
            "ix_source_statements_owner_coverage",
            "user_id",
            "account_id",
            "coverage_start",
            "coverage_end_exclusive",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    binding_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    account_id = Column(Integer, nullable=False)
    import_session_id = Column(
        Integer,
        ForeignKey("import_sessions.id"),
        nullable=False,
    )
    file_hash = Column(String(71), nullable=False)
    statement_generation = Column(String(255), nullable=False)
    generation_order_key = Column(String(512), nullable=False)
    raw_from_date = Column(String(100), nullable=False)
    raw_to_date = Column(String(100), nullable=False)
    coverage_start = Column(Date, nullable=False)
    coverage_end_exclusive = Column(Date, nullable=False)
    source_timezone = Column(String(100), nullable=False)
    normalized_external_account_ref = Column(String(255), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ExternalSourceObservation(Base):
    __tablename__ = "external_source_observations"
    __table_args__ = (
        UniqueConstraint(
            "binding_id",
            "external_source_event_id",
            "fingerprint_version",
            "source_payload_fingerprint",
            name="uq_external_source_observations_identity",
        ),
        UniqueConstraint(
            "id",
            "binding_id",
            name="uq_external_source_observations_binding_graph",
        ),
        ForeignKeyConstraint(
            ["binding_id", "user_id", "account_id"],
            [
                "import_source_bindings.id",
                "import_source_bindings.user_id",
                "import_source_bindings.account_id",
            ],
            name="fk_external_source_observations_binding_owner_graph",
        ),
        CheckConstraint(
            "event_kind IN ('TRADE', 'CORRECTION', 'CANCEL_BUST')",
            name="ck_external_source_observations_event_kind",
        ),
        CheckConstraint(
            "fingerprint_version > 0",
            name="ck_external_source_observations_fingerprint_version",
        ),
        CheckConstraint(
            "quantity IS NULL OR quantity > 0",
            name="ck_external_source_observations_quantity",
        ),
        CheckConstraint(
            "price IS NULL OR price > 0",
            name="ck_external_source_observations_price",
        ),
        CheckConstraint(
            "normalized_fee IS NULL OR normalized_fee >= 0",
            name="ck_external_source_observations_fee",
        ),
        Index(
            "ix_external_source_observations_binding_execution",
            "binding_id",
            "external_execution_id",
        ),
        Index(
            "ix_external_source_observations_binding_affected",
            "binding_id",
            "affected_external_execution_id",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    binding_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    account_id = Column(Integer, nullable=False)
    event_kind = Column(String(30), nullable=False)
    external_source_event_id = Column(String(255), nullable=False)
    external_execution_id = Column(String(255), nullable=True)
    affected_external_execution_id = Column(String(255), nullable=True)
    provider_declared_target_id = Column(String(255), nullable=True)
    fingerprint_version = Column(Integer, nullable=False)
    source_payload_fingerprint = Column(String(71), nullable=False)
    transaction_id = Column(String(255), nullable=False)
    source_order_key = Column(String(512), nullable=False)
    conid = Column(String(100), nullable=False)
    instrument_identity_json = Column(JSON, nullable=False)
    raw_side = Column(String(30), nullable=False)
    raw_open_close = Column(String(30), nullable=False)
    quantity = Column(Numeric(20, 8), nullable=True)
    price = Column(Numeric(20, 8), nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    source_timezone = Column(String(100), nullable=False)
    currency = Column(String(10), nullable=False)
    normalized_fee = Column(Numeric(20, 8), nullable=True)
    fee_currency = Column(String(10), nullable=True)
    execution_status = Column(String(100), nullable=False)
    normalized_payload_json = Column(JSON, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class StatementExecutionSighting(Base):
    __tablename__ = "statement_execution_sightings"
    __table_args__ = (
        UniqueConstraint(
            "statement_id",
            "external_source_event_id",
            "observation_id",
            name="uq_statement_execution_sightings_identity",
        ),
        UniqueConstraint(
            "id",
            "binding_id",
            name="uq_statement_execution_sightings_binding_graph",
        ),
        ForeignKeyConstraint(
            ["statement_id", "binding_id"],
            ["source_statements.id", "source_statements.binding_id"],
            name="fk_statement_sightings_statement_binding",
        ),
        ForeignKeyConstraint(
            ["observation_id", "binding_id"],
            [
                "external_source_observations.id",
                "external_source_observations.binding_id",
            ],
            name="fk_statement_sightings_observation_binding",
        ),
        ForeignKeyConstraint(
            ["binding_id", "user_id", "account_id"],
            [
                "import_source_bindings.id",
                "import_source_bindings.user_id",
                "import_source_bindings.account_id",
            ],
            name="fk_statement_sightings_binding_owner_graph",
        ),
        Index(
            "ix_statement_sightings_binding_generation",
            "binding_id",
            "generation_order_key",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    binding_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    account_id = Column(Integer, nullable=False)
    statement_id = Column(Integer, nullable=False)
    observation_id = Column(Integer, nullable=False)
    external_source_event_id = Column(String(255), nullable=False)
    generation_order_key = Column(String(512), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ExternalExecution(Base):
    __tablename__ = "external_executions"
    __table_args__ = (
        UniqueConstraint(
            "binding_id",
            "external_execution_id",
            name="uq_external_executions_binding_execution",
        ),
        UniqueConstraint(
            "id",
            "binding_id",
            name="uq_external_executions_binding_graph",
        ),
        UniqueConstraint(
            "binding_id",
            "canceled_by_observation_id",
            name="uq_external_executions_canceled_by",
        ),
        ForeignKeyConstraint(
            ["binding_id", "user_id", "account_id"],
            [
                "import_source_bindings.id",
                "import_source_bindings.user_id",
                "import_source_bindings.account_id",
            ],
            name="fk_external_executions_binding_owner_graph",
        ),
        ForeignKeyConstraint(
            ["current_trade_observation_id", "binding_id"],
            [
                "external_source_observations.id",
                "external_source_observations.binding_id",
            ],
            name="fk_external_executions_current_observation_binding",
        ),
        ForeignKeyConstraint(
            ["canceled_by_observation_id", "binding_id"],
            [
                "external_source_observations.id",
                "external_source_observations.binding_id",
            ],
            name="fk_external_executions_canceled_observation_binding",
        ),
        CheckConstraint(
            "disposition IN ('ACTIVE', 'ACCEPTED_TOMBSTONE')",
            name="ck_external_executions_disposition",
        ),
        CheckConstraint(
            "(disposition = 'ACTIVE' AND canceled_by_observation_id IS NULL) "
            "OR (disposition = 'ACCEPTED_TOMBSTONE' "
            "AND canceled_by_observation_id IS NOT NULL)",
            name="ck_external_executions_tombstone",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    binding_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    account_id = Column(Integer, nullable=False)
    external_execution_id = Column(String(255), nullable=False)
    current_trade_observation_id = Column(Integer, nullable=False)
    disposition = Column(String(30), nullable=False)
    canceled_by_observation_id = Column(Integer, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class ExternalTradeApplication(Base):
    __tablename__ = "external_trade_applications"
    __table_args__ = (
        UniqueConstraint(
            "external_execution_id",
            "application_version",
            name="uq_external_trade_applications_version",
        ),
        UniqueConstraint(
            "id",
            "binding_id",
            name="uq_external_trade_applications_binding_graph",
        ),
        ForeignKeyConstraint(
            ["external_execution_id", "binding_id"],
            ["external_executions.id", "external_executions.binding_id"],
            name="fk_external_trade_applications_execution_binding",
        ),
        ForeignKeyConstraint(
            ["source_observation_id", "binding_id"],
            [
                "external_source_observations.id",
                "external_source_observations.binding_id",
            ],
            name="fk_external_trade_applications_observation_binding",
        ),
        ForeignKeyConstraint(
            ["binding_id", "user_id", "account_id"],
            [
                "import_source_bindings.id",
                "import_source_bindings.user_id",
                "import_source_bindings.account_id",
            ],
            name="fk_external_trade_applications_binding_owner_graph",
        ),
        CheckConstraint(
            "application_version > 0",
            name="ck_external_trade_applications_version",
        ),
        CheckConstraint(
            "derived_direction IN ('LONG', 'SHORT')",
            name="ck_external_trade_applications_direction",
        ),
        CheckConstraint(
            "derived_action IN ('OPEN', 'ADD', 'REDUCE', 'CLOSE')",
            name="ck_external_trade_applications_action",
        ),
        CheckConstraint(
            "pre_quantity >= 0 AND post_quantity >= 0",
            name="ck_external_trade_applications_quantities",
        ),
        CheckConstraint(
            "(canonical_position_public_id IS NULL "
            "AND canonical_event_public_id IS NULL) "
            "OR (canonical_position_public_id IS NOT NULL "
            "AND canonical_event_public_id IS NOT NULL)",
            name="ck_external_trade_applications_canonical_pair",
        ),
        Index(
            "uq_external_trade_applications_active",
            "external_execution_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
            postgresql_where=text("is_active"),
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    binding_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    account_id = Column(Integer, nullable=False)
    external_execution_id = Column(Integer, nullable=False)
    source_observation_id = Column(Integer, nullable=False)
    application_version = Column(Integer, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    derived_direction = Column(String(10), nullable=False)
    derived_action = Column(String(20), nullable=False)
    pre_quantity = Column(Numeric(20, 8), nullable=False)
    post_quantity = Column(Numeric(20, 8), nullable=False)
    canonical_position_public_id = Column(String(36), nullable=True)
    canonical_event_public_id = Column(String(36), nullable=True)
    applied_import_session_id = Column(
        Integer,
        ForeignKey("import_sessions.id"),
        nullable=False,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    superseded_at = Column(DateTime(timezone=True), nullable=True)


class StatementCoverageAcceptance(Base):
    __tablename__ = "statement_coverage_acceptances"
    __table_args__ = (
        UniqueConstraint(
            "binding_id",
            "statement_id",
            name="uq_statement_coverage_acceptances_binding_statement",
        ),
        ForeignKeyConstraint(
            ["statement_id", "binding_id"],
            ["source_statements.id", "source_statements.binding_id"],
            name="fk_statement_coverage_acceptances_statement_binding",
        ),
        ForeignKeyConstraint(
            ["binding_id", "user_id", "account_id"],
            [
                "import_source_bindings.id",
                "import_source_bindings.user_id",
                "import_source_bindings.account_id",
            ],
            name="fk_statement_coverage_acceptances_binding_owner_graph",
        ),
        CheckConstraint(
            "accepted_source_state_revision > 0",
            name="ck_statement_coverage_acceptances_revision",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    binding_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    account_id = Column(Integer, nullable=False)
    statement_id = Column(Integer, nullable=False)
    import_session_id = Column(
        Integer,
        ForeignKey("import_sessions.id"),
        nullable=False,
    )
    operation_idempotency_id = Column(
        Integer,
        ForeignKey("idempotency_keys.id"),
        nullable=False,
    )
    accepted_source_state_revision = Column(Integer, nullable=False)
    accepted_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class SourceReconciliationCase(Base):
    __tablename__ = "source_reconciliation_cases"
    __table_args__ = (
        UniqueConstraint(
            "binding_id",
            "trigger_sighting_id",
            "case_kind",
            "against_source_state_hash",
            name="uq_source_reconciliation_cases_trigger_episode",
        ),
        UniqueConstraint(
            "id",
            "binding_id",
            name="uq_source_reconciliation_cases_binding_graph",
        ),
        ForeignKeyConstraint(
            ["binding_id", "user_id", "account_id"],
            [
                "import_source_bindings.id",
                "import_source_bindings.user_id",
                "import_source_bindings.account_id",
            ],
            name="fk_source_reconciliation_cases_binding_owner_graph",
        ),
        ForeignKeyConstraint(
            ["conflict_observation_id", "binding_id"],
            [
                "external_source_observations.id",
                "external_source_observations.binding_id",
            ],
            name="fk_source_reconciliation_cases_observation_binding",
        ),
        ForeignKeyConstraint(
            ["trigger_sighting_id", "binding_id"],
            [
                "statement_execution_sightings.id",
                "statement_execution_sightings.binding_id",
            ],
            name="fk_source_reconciliation_cases_trigger_binding",
        ),
        ForeignKeyConstraint(
            ["winning_sighting_id", "binding_id"],
            [
                "statement_execution_sightings.id",
                "statement_execution_sightings.binding_id",
            ],
            name="fk_source_reconciliation_cases_winner_binding",
        ),
        CheckConstraint(
            "state IN ('OPEN', 'RESOLVING', 'DIVERGED_REJECTED', "
            "'RESOLVED_APPLIED', "
            "'RESOLVED_SUPERSEDED_BY_LATER_AUTHORITY')",
            name="ck_source_reconciliation_cases_state",
        ),
        CheckConstraint(
            "against_source_state_schema_version > 0",
            name="ck_source_reconciliation_cases_schema_version",
        ),
        Index(
            "uq_source_reconciliation_cases_nonterminal",
            "binding_id",
            "conflict_observation_id",
            "case_kind",
            "against_source_state_hash",
            unique=True,
            sqlite_where=text(
                "state IN ('OPEN', 'RESOLVING', 'DIVERGED_REJECTED')"
            ),
            postgresql_where=text(
                "state IN ('OPEN', 'RESOLVING', 'DIVERGED_REJECTED')"
            ),
        ),
        Index(
            "ix_source_reconciliation_cases_binding_state",
            "binding_id",
            "state",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    binding_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    account_id = Column(Integer, nullable=False)
    conflict_observation_id = Column(Integer, nullable=False)
    trigger_sighting_id = Column(Integer, nullable=False)
    case_kind = Column(String(80), nullable=False)
    state = Column(String(60), nullable=False, default=SourceReconciliationState.OPEN.value)
    against_source_state_schema_version = Column(Integer, nullable=False)
    against_source_state_hash = Column(String(71), nullable=False)
    against_source_state_snapshot_json = Column(JSON, nullable=False)
    selected_target_external_execution_id = Column(String(255), nullable=True)
    resolution_actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    resolution_reason = Column(Text, nullable=True)
    resolution_request_id = Column(String(100), nullable=True)
    winning_sighting_id = Column(Integer, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class SourceCaseEvidenceSighting(Base):
    __tablename__ = "source_case_evidence_sightings"
    __table_args__ = (
        UniqueConstraint(
            "case_id",
            "sighting_id",
            name="uq_source_case_evidence_sightings_case_sighting",
        ),
        ForeignKeyConstraint(
            ["case_id", "binding_id"],
            [
                "source_reconciliation_cases.id",
                "source_reconciliation_cases.binding_id",
            ],
            name="fk_source_case_evidence_sightings_case_binding",
        ),
        ForeignKeyConstraint(
            ["sighting_id", "binding_id"],
            [
                "statement_execution_sightings.id",
                "statement_execution_sightings.binding_id",
            ],
            name="fk_source_case_evidence_sightings_sighting_binding",
        ),
        ForeignKeyConstraint(
            ["binding_id", "user_id", "account_id"],
            [
                "import_source_bindings.id",
                "import_source_bindings.user_id",
                "import_source_bindings.account_id",
            ],
            name="fk_source_case_evidence_sightings_binding_owner_graph",
        ),
    )

    id = Column(Integer, primary_key=True)
    binding_id = Column(Integer, nullable=False)
    user_id = Column(Integer, nullable=False)
    account_id = Column(Integer, nullable=False)
    case_id = Column(Integer, nullable=False)
    sighting_id = Column(Integer, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


_IMMUTABLE_SOURCE_EVIDENCE_MODELS = (
    SourceStatement,
    ExternalSourceObservation,
    StatementExecutionSighting,
    StatementCoverageAcceptance,
    SourceCaseEvidenceSighting,
)


@event.listens_for(Session, "before_flush")
def _prevent_source_evidence_mutation(session, flush_context, instances) -> None:
    for item in session.deleted:
        if isinstance(item, _IMMUTABLE_SOURCE_EVIDENCE_MODELS):
            raise ValueError("Source evidence is append-only and cannot be deleted")
    for item in session.dirty:
        if isinstance(item, _IMMUTABLE_SOURCE_EVIDENCE_MODELS) and session.is_modified(
            item,
            include_collections=False,
        ):
            raise ValueError("Source evidence is immutable")


class SystemSetting(Base):
    """全局系统设置 (Admin Only)"""
    __tablename__ = "system_settings"
    
    key = Column(String(50), primary_key=True)  # 配置键，如 'finnhub_api_key'
    value = Column(Text, nullable=True)         # 配置值
    description = Column(String(200), nullable=True) # 描述
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class PlatformSetting(Base):
    __tablename__ = "platform_settings"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(100), unique=True, index=True, nullable=False)
    value = Column(Text, nullable=True)
    description = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class IntegrationCredential(Base):
    __tablename__ = "integration_credentials"

    id = Column(Integer, primary_key=True, index=True)
    provider_key = Column(String(50), nullable=False)
    credential_key = Column(String(100), nullable=False)
    secret_ciphertext = Column(Text, nullable=False)
    description = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("provider_key", "credential_key", name="uq_integration_credentials_provider_key"),
    )


class FeatureFlag(Base):
    __tablename__ = "feature_flags"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(100), unique=True, index=True, nullable=False)
    enabled = Column(Boolean, default=False, nullable=False)
    actor_targets = Column(JSON, default=list)
    rollout_percentage = Column(Integer, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    description = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class TradingPosition(Base):
    __tablename__ = "trading_positions"
    __table_args__ = (
        Index(
            "uq_trading_position_financially_open_side",
            "account_id",
            "instrument_id",
            "side",
            unique=True,
            postgresql_where=text("financially_open"),
            sqlite_where=text("financially_open = 1"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    account_id = Column(Integer, ForeignKey("trading_accounts.id"), nullable=False)
    instrument_id = Column(Integer, ForeignKey("trade_instruments.id"), nullable=False)
    strategy_id = Column(Integer, ForeignKey("strategies.id"), nullable=True)
    status = Column(SQLEnum(TradingPositionStatus), nullable=False, default=TradingPositionStatus.OPEN)
    side = Column(SQLEnum(TradingPositionSide), nullable=False)
    opened_at = Column(DateTime(timezone=True), nullable=False)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    opening_event_id = Column(Integer, nullable=True)
    closing_event_id = Column(Integer, nullable=True)
    base_currency = Column(String(10), nullable=False)
    cost_basis_method = Column(String(20), nullable=False, default="FIFO")
    quantity_opened = Column(Numeric(20, 8), nullable=True, default=0)
    quantity_closed = Column(Numeric(20, 8), nullable=True, default=0)
    avg_open_price = Column(Numeric(20, 8), nullable=True)
    avg_close_price = Column(Numeric(20, 8), nullable=True)
    realized_pnl_gross = Column(Numeric(20, 8), nullable=True, default=0)
    realized_pnl_net = Column(Numeric(20, 8), nullable=True, default=0)
    total_fees = Column(Numeric(20, 8), nullable=True, default=0)
    financially_open = Column(Boolean, nullable=False, default=True)
    holding_period_seconds = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="truth_positions")
    account = relationship("TradingAccount", back_populates="truth_positions")
    instrument = relationship("TradeInstrument", back_populates="positions")
    strategy = relationship("Strategy")
    events = relationship(
        "PositionEvent",
        back_populates="position",
        order_by="PositionEvent.event_time, PositionEvent.sequence_no",
    )
    ledger_entries = relationship("AccountLedgerEntry", back_populates="position", order_by="AccountLedgerEntry.occurred_at")


class PositionEvent(Base):
    __tablename__ = "position_events"
    __table_args__ = (
        UniqueConstraint(
            "position_id",
            "sequence_no",
            name="uq_position_event_sequence",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    position_id = Column(Integer, ForeignKey("trading_positions.id"), nullable=False)
    account_id = Column(Integer, ForeignKey("trading_accounts.id"), nullable=False)
    instrument_id = Column(Integer, ForeignKey("trade_instruments.id"), nullable=False)
    event_type = Column(SQLEnum(PositionEventType), nullable=False)
    event_time = Column(DateTime(timezone=True), nullable=False)
    sequence_no = Column(Integer, nullable=False, default=0)
    side_effect = Column(String(20), nullable=True)
    quantity = Column(Numeric(20, 8), nullable=True)
    price = Column(Numeric(20, 8), nullable=True)
    currency = Column(String(10), nullable=True)
    gross_amount = Column(Numeric(20, 8), nullable=True)
    fee_amount = Column(Numeric(20, 8), nullable=True)
    fee_currency = Column(String(10), nullable=True)
    fx_rate_to_account_ccy = Column(Numeric(20, 8), nullable=True)
    realized_pnl_gross = Column(Numeric(20, 8), nullable=True)
    realized_pnl_net = Column(Numeric(20, 8), nullable=True)
    broker_exec_id = Column(String(255), nullable=True)
    external_order_id = Column(String(255), nullable=True)
    input_source = Column(String(50), nullable=True)
    source_run_id = Column(String(100), nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    request_id = Column(String(100), nullable=True)
    reason = Column(Text, nullable=True)
    emotion = Column(String(50), nullable=True)
    confidence = Column(Integer, nullable=True)
    thesis = Column(Text, nullable=True)
    edge_source = Column(Text, nullable=True)
    disconfirming_evidence = Column(Text, nullable=True)
    invalidation_rule = Column(Text, nullable=True)
    expected_holding_period = Column(String(100), nullable=True)
    planned_exit_rule = Column(Text, nullable=True)
    sizing_rationale = Column(Text, nullable=True)
    checklist_snapshot = Column(JSON, nullable=True)
    note = Column(Text, nullable=True)
    is_adjustment = Column(Boolean, nullable=False, default=False)
    reverses_event_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship(
        "User",
        back_populates="position_events_v2",
        foreign_keys=[user_id],
    )
    position = relationship("TradingPosition", back_populates="events")
    account = relationship("TradingAccount")
    instrument = relationship("TradeInstrument")
    ledger_entries = relationship("AccountLedgerEntry", back_populates="position_event")


_IMMUTABLE_POSITION_EVENT_FINANCIAL_FIELDS = {
    "position_id",
    "account_id",
    "instrument_id",
    "event_type",
    "event_time",
    "sequence_no",
    "side_effect",
    "quantity",
    "price",
    "currency",
    "gross_amount",
    "fee_amount",
    "fee_currency",
    "fx_rate_to_account_ccy",
    "reverses_event_id",
}


@event.listens_for(Session, "before_flush")
def _prevent_posted_position_event_financial_mutation(
    session,
    flush_context,
    instances,
) -> None:
    for position_event in session.deleted:
        if (
            isinstance(position_event, PositionEvent)
            and inspect(position_event).persistent
        ):
            raise ValueError("Position events are immutable")
    for position_event in session.dirty:
        if not isinstance(position_event, PositionEvent) or not inspect(position_event).persistent:
            continue
        state = inspect(position_event)
        if any(
            state.attrs[field].history.has_changes()
            for field in _IMMUTABLE_POSITION_EVENT_FINANCIAL_FIELDS
        ):
            raise ValueError("Posted position-event financial fields are immutable")


class AccountLedgerEntry(Base):
    __tablename__ = "account_ledger_entries"
    __table_args__ = (
        UniqueConstraint(
            "source_fact_public_id",
            "posting_kind",
            name="uq_account_ledger_source_fact_posting_kind",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    account_id = Column(Integer, ForeignKey("trading_accounts.id"), nullable=False)
    position_id = Column(Integer, ForeignKey("trading_positions.id"), nullable=True)
    position_event_id = Column(Integer, ForeignKey("position_events.id"), nullable=True)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True)
    reverses_ledger_entry_id = Column(
        Integer,
        ForeignKey("account_ledger_entries.id"),
        nullable=True,
    )
    entry_type = Column(SQLEnum(AccountLedgerEntryType), nullable=False)
    source_fact_public_id = Column(
        String(36),
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    posting_kind = Column(
        String(50),
        nullable=False,
        default=LedgerPostingKind.LEGACY_UNRESOLVED.value,
    )
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    currency = Column(String(10), nullable=False)
    amount = Column(Numeric(20, 8), nullable=False)
    amount_account_ccy = Column(Numeric(20, 8), nullable=True)
    fx_rate_to_account_ccy = Column(Numeric(20, 8), nullable=True)
    source = Column(String(50), nullable=True)
    source_run_id = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User", back_populates="account_ledger_entries")
    account = relationship("TradingAccount", back_populates="ledger_entries")
    position = relationship("TradingPosition", back_populates="ledger_entries")
    position_event = relationship("PositionEvent", back_populates="ledger_entries")
    transaction = relationship("Transaction", back_populates="ledger_entries")
    reversed_entry = relationship(
        "AccountLedgerEntry",
        remote_side=[id],
        foreign_keys=[reverses_ledger_entry_id],
    )


@event.listens_for(Session, "before_flush")
def _prevent_account_ledger_mutation(session, flush_context, instances) -> None:
    for entry in session.deleted:
        if isinstance(entry, AccountLedgerEntry) and inspect(entry).persistent:
            raise ValueError("Account ledger entries are append-only")
    for entry in session.dirty:
        if (
            isinstance(entry, AccountLedgerEntry)
            and inspect(entry).persistent
            and session.is_modified(entry, include_collections=False)
        ):
            raise ValueError("Account ledger entries are append-only")


class AccountingReconciliationCase(Base):
    __tablename__ = "accounting_reconciliation_cases"
    __table_args__ = (
        Index(
            "ix_accounting_reconciliation_account_status",
            "account_id",
            "status",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        unique=True,
        index=True,
        nullable=False,
        default=lambda: str(uuid.uuid4()),
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    account_id = Column(
        Integer,
        ForeignKey("trading_accounts.id"),
        nullable=False,
    )
    original_ledger_entry_id = Column(
        Integer,
        ForeignKey("account_ledger_entries.id"),
        nullable=True,
    )
    status = Column(String(20), nullable=False, default="OPEN")
    issue_code = Column(String(100), nullable=False)
    details_json = Column(JSON, nullable=False, default=dict)
    resolution_note = Column(Text, nullable=True)
    resolved_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    account = relationship(
        "TradingAccount",
        back_populates="accounting_reconciliation_cases",
    )
    original_ledger_entry = relationship(
        "AccountLedgerEntry",
        foreign_keys=[original_ledger_entry_id],
    )


class BrokerSyncRun(Base):
    __tablename__ = "broker_sync_runs"
    __table_args__ = (
        Index("ix_broker_sync_runs_user_provider_created", "user_id", "provider", "created_at"),
        Index("ix_broker_sync_runs_status_created", "status", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    provider = Column(String(50), nullable=False)
    market_type = Column(String(50), nullable=True)
    status = Column(String(30), nullable=False, default="RUNNING")
    requested_start_date = Column(Date, nullable=True)
    requested_end_date = Column(Date, nullable=True)
    records_fetched = Column(Integer, nullable=False, default=0)
    records_inserted = Column(Integer, nullable=False, default=0)
    records_skipped = Column(Integer, nullable=False, default=0)
    error_message = Column(Text, nullable=True)
    metadata_json = Column("metadata", JSON, nullable=True, default=dict)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User")
    executions = relationship("BrokerExecution", back_populates="sync_run", order_by="BrokerExecution.trade_time")


class BrokerExecution(Base):
    __tablename__ = "broker_executions"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_broker_executions_idempotency_key"),
        Index("ix_broker_executions_user_provider_time", "user_id", "provider", "trade_time"),
        Index("ix_broker_executions_symbol_time", "symbol", "trade_time"),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    sync_run_id = Column(Integer, ForeignKey("broker_sync_runs.id"), nullable=True)
    provider = Column(String(50), nullable=False)
    market_type = Column(String(50), nullable=True)
    account_ref = Column(String(100), nullable=True)
    symbol = Column(String(100), nullable=False)
    side = Column(String(20), nullable=False)
    quantity = Column(Numeric(20, 8), nullable=False)
    price = Column(Numeric(20, 8), nullable=False)
    trade_time = Column(DateTime(timezone=True), nullable=False)
    currency = Column(String(10), nullable=True)
    commission = Column(Numeric(20, 8), nullable=True)
    commission_currency = Column(String(10), nullable=True)
    external_trade_id = Column(String(255), nullable=False)
    external_order_id = Column(String(255), nullable=True)
    idempotency_key = Column(String(500), nullable=False)
    raw_payload = Column(JSON, nullable=False, default=dict)
    import_status = Column(String(30), nullable=False, default="RAW")
    position_event_id = Column(Integer, ForeignKey("position_events.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User")
    sync_run = relationship("BrokerSyncRun", back_populates="executions")
    position_event = relationship("PositionEvent")


class JobDefinition(Base):
    __tablename__ = "job_definitions"

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    key = Column(String(120), unique=True, index=True, nullable=False)
    display_name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    queue_name = Column(String(80), nullable=False, default="default")
    retry_policy = Column(JSON, nullable=True, default=dict)
    timeout_seconds = Column(Integer, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    runs = relationship("JobRun", back_populates="definition", order_by="JobRun.created_at")


class JobRun(Base):
    __tablename__ = "job_runs"
    __table_args__ = (
        Index("ix_job_runs_status_next_run", "status", "next_run_at"),
        Index("ix_job_runs_user_created", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    job_definition_id = Column(Integer, ForeignKey("job_definitions.id"), nullable=False)
    idempotency_key = Column(String(255), nullable=True, index=True)
    status = Column(SQLEnum(JobRunStatus), nullable=False, default=JobRunStatus.QUEUED, index=True)
    priority = Column(Integer, nullable=False, default=0)
    payload = Column(JSON, nullable=True, default=dict)
    result = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    max_attempts = Column(Integer, nullable=False, default=1)
    queue_name = Column(String(80), nullable=False, default="default")
    locked_by = Column(String(120), nullable=True)
    locked_at = Column(DateTime(timezone=True), nullable=True)
    next_run_at = Column(DateTime(timezone=True), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User")
    definition = relationship("JobDefinition", back_populates="runs")
    events = relationship("JobRunEvent", back_populates="job_run", order_by="JobRunEvent.created_at")
    idempotency_records = relationship("IdempotencyKey", back_populates="job_run")


class JobRunEvent(Base):
    __tablename__ = "job_run_events"

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    job_run_id = Column(Integer, ForeignKey("job_runs.id"), nullable=False)
    event_type = Column(SQLEnum(JobRunEventType), nullable=False)
    from_status = Column(SQLEnum(JobRunStatus), nullable=True)
    to_status = Column(SQLEnum(JobRunStatus), nullable=True)
    message = Column(Text, nullable=True)
    metadata_json = Column("metadata", JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    job_run = relationship("JobRun", back_populates="events")


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "scope",
            "key",
            name="uq_idempotency_keys_user_scope_key",
        ),
        Index(
            "uq_idempotency_keys_system_scope_key",
            "scope",
            "key",
            unique=True,
            postgresql_where=text("user_id IS NULL"),
            sqlite_where=text("user_id IS NULL"),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    scope = Column(String(120), nullable=False)
    key = Column(String(255), nullable=False)
    request_hash = Column(String(255), nullable=False)
    status = Column(String(40), nullable=False, default="IN_PROGRESS")
    response_json = Column(JSON, nullable=True)
    job_run_id = Column(Integer, ForeignKey("job_runs.id"), nullable=True)
    source_fact_public_id = Column(String(36), nullable=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User")
    job_run = relationship("JobRun", back_populates="idempotency_records")


class BusinessLock(Base):
    __tablename__ = "business_locks"
    __table_args__ = (
        UniqueConstraint("scope", "resource_key", name="uq_business_locks_scope_resource"),
        Index("ix_business_locks_status_expires", "status", "expires_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    scope = Column(String(120), nullable=False, index=True)
    resource_key = Column(String(255), nullable=False, index=True)
    owner_id = Column(String(120), nullable=False)
    owner_type = Column(String(80), nullable=False, default="job_run")
    status = Column(SQLEnum(BusinessLockStatus), nullable=False, default=BusinessLockStatus.ACTIVE, index=True)
    metadata_json = Column("metadata", JSON, nullable=True, default=dict)
    acquired_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    released_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class DerivedTimelineSnapshot(Base):
    __tablename__ = "derived_timeline_snapshots"
    __table_args__ = (
        UniqueConstraint("user_id", "trading_position_public_id", name="uq_derived_timeline_snapshots_user_position"),
        Index("ix_derived_timeline_snapshots_user_refreshed", "user_id", "refreshed_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    trading_position_public_id = Column(String(100), nullable=False, index=True)
    source = Column(String(120), nullable=False)
    snapshot_json = Column(JSON, nullable=False, default=dict)
    refreshed_by_job_run_public_id = Column(String(36), nullable=True, index=True)
    refreshed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User")


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    __table_args__ = (
        Index("ix_outbox_events_status_available", "status", "available_at"),
        Index("ix_outbox_events_aggregate", "aggregate_type", "aggregate_public_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    aggregate_type = Column(String(100), nullable=False)
    aggregate_public_id = Column(String(100), nullable=True)
    event_type = Column(String(150), nullable=False)
    queue_name = Column(String(80), nullable=False, default="default")
    dedupe_key = Column(String(255), unique=True, nullable=True)
    payload = Column(JSON, nullable=False, default=dict)
    status = Column(SQLEnum(OutboxEventStatus), nullable=False, default=OutboxEventStatus.PENDING, index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    available_at = Column(DateTime(timezone=True), nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    user = relationship("User")


class Position(Base):
    """持仓记录 - 汇总同标的的交易批次"""
    __tablename__ = "positions"
    
    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    account_id = Column(Integer, ForeignKey("trading_accounts.id"), nullable=True)
    strategy_id = Column(Integer, ForeignKey("strategies.id"), nullable=True)
    
    symbol = Column(String(50), nullable=False, index=True)
    exchange = Column(String(50), nullable=False)
    asset_type = Column(String(20), nullable=True)  # Enhanced Type: EQUITY, ETF_BOND, etc.
    direction = Column(SQLEnum(PositionDirection), nullable=False)  # LONG or SHORT
    status = Column(SQLEnum(PositionStatus), default=PositionStatus.OPEN, index=True)
    
    # Aggregated Values (updated on each batch)
    total_quantity = Column(Numeric(20, 8), default=0)  # Current holding
    average_entry_price = Column(Numeric(20, 8), nullable=True)  # Weighted avg
    realized_pnl = Column(Numeric(20, 8), default=0)  # Sum of closed batch PnLs
    
    # Timestamps
    opened_at = Column(DateTime(timezone=True), nullable=False)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    
    # Review (applied when position is fully closed)
    trade_review = Column(Text, nullable=True)
    screenshots = Column(JSON, default=list)
    lessons = Column(JSON, default=list)
    rating = Column(Integer, nullable=True)
    
    # Phase 1: Pre-Trade Checklist Responses
    checklist_responses = Column(JSON, nullable=True)  # {"1": true, "2": false, ...}
    checklist_completed_at = Column(DateTime(timezone=True), nullable=True)
    
    # Phase 1: Plan Drift Detection
    planned_entry_price = Column(Numeric(20, 8), nullable=True)   # 计划入场价
    planned_stop_loss = Column(Numeric(20, 8), nullable=True)     # 计划止损价
    planned_take_profit = Column(JSON, nullable=True)             # 计划止盈价 [{"price": 100, "percent": 50}, ...]
    
    # Phase 2: MAE/MFE Analysis
    max_price_during_hold = Column(Numeric(20, 8), nullable=True) # 持仓期间最高价 (MFE for Long, MAE for Short)
    min_price_during_hold = Column(Numeric(20, 8), nullable=True) # 持仓期间最低价 (MAE for Long, MFE for Short)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    asset_metadata_symbol = Column(String(50), ForeignKey("asset_metadata.symbol"), nullable=True)
    
    # Relationships
    user = relationship("User", back_populates="positions")
    trading_account = relationship("TradingAccount")
    strategy = relationship("Strategy")
    asset_metadata = relationship("AssetMetadata")
    batches = relationship("TradeBatch", back_populates="position", order_by="TradeBatch.time")
    



class TradeBatch(Base):
    """交易批次 - 加仓/减仓记录"""
    __tablename__ = "trade_batches"
    
    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    position_id = Column(Integer, ForeignKey("positions.id"), nullable=False)
    
    type = Column(SQLEnum(BatchType), nullable=False)  # ENTRY or EXIT
    price = Column(Numeric(20, 8), nullable=False)
    quantity = Column(Numeric(20, 8), nullable=False)
    time = Column(DateTime(timezone=True), nullable=False)
    
    # Decision Records
    reason = Column(Text, nullable=True)
    emotion = Column(String(50), nullable=True)
    confidence = Column(Integer, nullable=True)  # 1-5
    
    # PnL (only for EXIT batches)
    pnl = Column(Numeric(20, 8), nullable=True)  # Computed on exit
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    position = relationship("Position", back_populates="batches")


class DailySnapshot(Base):
    """每日资产快照 - 记录每日总资产净值"""
    __tablename__ = "daily_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    date = Column(Date, nullable=False, index=True)
    total_equity = Column(Numeric(20, 2), nullable=False)   # 总权益 (Cash + Market Value)
    total_assets = Column(Numeric(20, 2), nullable=False)   # 总资产 (Gross)
    total_liabilities = Column(Numeric(20, 2), nullable=False) # 总负债
    net_transfers = Column(Numeric(20, 2), default=0)       # 当日净充提
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    # Relationships
    user = relationship("User", back_populates="daily_snapshots")


class TransactionType(str, enum.Enum):
    DEPOSIT = "DEPOSIT"
    WITHDRAWAL = "WITHDRAWAL"
    INTEREST = "INTEREST"
    FEE = "FEE"
    TRANSFER_IN = "TRANSFER_IN"
    TRANSFER_OUT = "TRANSFER_OUT"


class Transaction(Base):
    """资金流水 - 记录充提、利息、费用等"""
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint(
            "reverses_transaction_id",
            name="uq_transaction_reverses_transaction",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    account_id = Column(Integer, ForeignKey("trading_accounts.id"), nullable=False)
    
    type = Column(SQLEnum(TransactionType), nullable=False)
    amount = Column(Numeric(20, 2), nullable=False) # Signed amount: Deposit (+), Withdrawal (-)
    currency = Column(String(10), default="USD")
    date = Column(DateTime(timezone=True), nullable=False, default=func.now())
    description = Column(Text, nullable=True)
    related_tx_id = Column(Integer, nullable=True) # For transfers between accounts
    reverses_transaction_id = Column(
        Integer,
        ForeignKey("transactions.id"),
        nullable=True,
    )
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    request_id = Column(String(100), nullable=True)
    reversal_reason = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    trading_account = relationship("TradingAccount", back_populates="transactions")
    ledger_entries = relationship("AccountLedgerEntry", back_populates="transaction")
    reversed_transaction = relationship(
        "Transaction",
        remote_side=[id],
        foreign_keys=[reverses_transaction_id],
    )


@event.listens_for(Session, "before_flush")
def _prevent_posted_transaction_mutation(session, flush_context, instances) -> None:
    for transaction in session.deleted:
        if isinstance(transaction, Transaction) and inspect(transaction).persistent:
            raise ValueError("Posted transactions are immutable")
    for transaction in session.dirty:
        if (
            isinstance(transaction, Transaction)
            and inspect(transaction).persistent
            and session.is_modified(transaction, include_collections=False)
        ):
            raise ValueError("Posted transactions are immutable")


class AIAnalysisResult(Base):
    """AI 分析结果持久化"""
    __tablename__ = "ai_analysis_results"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    analysis_type = Column(String(50), nullable=False) # e.g. "daily_summary", "time_analysis"
    ai_insights = Column(Text, nullable=True)          # Markdown content
    raw_data = Column(JSON, nullable=True)             # Chart data etc.
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    user = relationship("User")


class InsightRun(Base):
    """Auditable AI or analytics run that can produce evidence-linked artifacts."""
    __tablename__ = "insight_runs"

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    run_type = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False, default="RUNNING")
    prompt_version = Column(String(100), nullable=True)
    input_refs = Column(JSON, nullable=False, default=list)
    started_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    error_code = Column(String(100), nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User")
    artifacts = relationship("InsightArtifact", back_populates="run", order_by="InsightArtifact.created_at")


class InsightArtifact(Base):
    """Evidence-linked output produced by an InsightRun."""
    __tablename__ = "insight_artifacts"

    id = Column(Integer, primary_key=True, index=True)
    public_id = Column(String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4()))
    insight_run_id = Column(Integer, ForeignKey("insight_runs.id"), nullable=False, index=True)
    artifact_type = Column(String(64), nullable=False)
    title = Column(String(255), nullable=False)
    summary = Column(Text, nullable=False)
    content_markdown = Column(Text, nullable=True)
    payload = Column(JSON, nullable=False, default=dict)
    evidence_refs = Column(JSON, nullable=False, default=list)
    chart_schema = Column(JSON, nullable=True)
    trust_meta = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    run = relationship("InsightRun", back_populates="artifacts")


# ---------------------------------------------------------------------------
# Decision journal (PJ-006 slice 1, append-only)
# ---------------------------------------------------------------------------


class DecisionImpulse(Base):
    """Append-only impulse head row holding immutable identity and clock fields."""

    __tablename__ = "decision_impulses"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_decision_impulses_owner_graph"),
        CheckConstraint(
            "entry_mode IN ('LIVE', 'BACKFILL')",
            name="ck_decision_impulses_entry_mode",
        ),
        CheckConstraint(
            "entry_mode = 'LIVE' OR length(trim(backfill_reason)) > 0",
            name="ck_decision_impulses_backfill_reason",
        ),
        CheckConstraint(
            "contrarian_answer IN ('WOULD_BUY', 'WOULD_NOT_BUY', 'UNSURE')",
            name="ck_decision_impulses_contrarian_answer",
        ),
        Index("ix_decision_impulses_user_occurred", "user_id", "occurred_at"),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    entry_mode = Column(String(10), nullable=False)
    occurred_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    backfill_reason = Column(Text, nullable=False, default="")
    contrarian_answer = Column(String(16), nullable=False)
    request_id = Column(String(100), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class DecisionImpulseVersion(Base):
    """Append-only snapshot version of an impulse."""

    __tablename__ = "decision_impulse_versions"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "user_id",
            name="uq_decision_impulse_versions_owner_graph",
        ),
        UniqueConstraint(
            "impulse_id",
            "version_no",
            name="uq_decision_impulse_versions_no",
        ),
        ForeignKeyConstraint(
            ["impulse_id", "user_id"],
            ["decision_impulses.id", "decision_impulses.user_id"],
            name="fk_decision_impulse_versions_head_owner",
        ),
        CheckConstraint("version_no >= 1", name="ck_decision_impulse_versions_no"),
        CheckConstraint(
            "change_kind IN ('CREATE', 'REVISE', 'REVIEW', 'REVISE_REVIEW', "
            "'ARCHIVE_UNREVIEWED', 'WITHDRAW')",
            name="ck_decision_impulse_versions_change_kind",
        ),
        CheckConstraint(
            "change_kind = 'CREATE' OR change_kind = 'REVIEW' "
            "OR length(trim(reason)) > 0",
            name="ck_decision_impulse_versions_reason",
        ),
        CheckConstraint(
            "length(trim(symbol)) > 0",
            name="ck_decision_impulse_versions_symbol",
        ),
        CheckConstraint(
            "market IN ('US', 'HK', 'CRYPTO', 'OTHER')",
            name="ck_decision_impulse_versions_market",
        ),
        CheckConstraint(
            "intended_action IN ('BUY', 'ADD', 'SELL', 'REDUCE', 'SHORT', 'OTHER')",
            name="ck_decision_impulse_versions_intended_action",
        ),
        CheckConstraint(
            "trigger_type IN ('SURGE_CHASE', 'DIP_BUY', 'PANIC_STOP', "
            "'SOCIAL_MEDIA', 'NEWS', 'OTHER')",
            name="ck_decision_impulse_versions_trigger_type",
        ),
        CheckConstraint(
            "seen_price_currency IS NULL OR seen_price_currency IN ('USD', 'HKD', 'USDT')",
            name="ck_decision_impulse_versions_seen_price_currency",
        ),
        CheckConstraint(
            "seen_price IS NULL OR ("
            "CAST(seen_price AS NUMERIC) > 0 "
            "AND seen_price_currency IS NOT NULL "
            "AND length(trim(seen_price_source)) > 0"
            ")",
            name="ck_decision_impulse_versions_seen_price",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'ABANDONED', 'EXECUTED', "
            "'EXECUTED_PENDING_LINK', 'ARCHIVED_UNREVIEWED', 'WITHDRAWN')",
            name="ck_decision_impulse_versions_status",
        ),
        CheckConstraint(
            "review_judgement IS NULL OR review_judgement IN ('RIGHT', 'WRONG', 'UNCLEAR')",
            name="ck_decision_impulse_versions_review_judgement",
        ),
        Index("ix_decision_impulse_versions_user_status", "user_id", "status"),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    impulse_id = Column(Integer, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    version_no = Column(Integer, nullable=False)
    change_kind = Column(String(24), nullable=False)
    reason = Column(Text, nullable=False, default="")
    symbol = Column(String(32), nullable=False)
    market = Column(String(10), nullable=False)
    intended_action = Column(String(12), nullable=False)
    trigger_type = Column(String(16), nullable=False)
    trigger_note = Column(String(500), nullable=False, default="")
    intent_note = Column(String(500), nullable=False, default="")
    seen_price = Column(ValuationAmount(), nullable=True)
    seen_price_currency = Column(String(8), nullable=True)
    seen_price_source = Column(String(120), nullable=False, default="")
    cooldown_until = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(24), nullable=False)
    review_judgement = Column(String(12), nullable=True)
    review_note = Column(String(1000), nullable=False, default="")
    pending_link_note = Column(String(300), nullable=False, default="")
    request_id = Column(String(100), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class DecisionImpulseTradeLink(Base):
    """Append-only trade public-ID links attached to an impulse version (no FK to trade tables)."""

    __tablename__ = "decision_impulse_trade_links"
    __table_args__ = (
        UniqueConstraint(
            "impulse_version_id",
            "position_event_public_id",
            name="uq_decision_impulse_trade_links_version_event",
        ),
        ForeignKeyConstraint(
            ["impulse_version_id", "user_id"],
            ["decision_impulse_versions.id", "decision_impulse_versions.user_id"],
            name="fk_decision_impulse_trade_links_version_owner",
        ),
        CheckConstraint(
            "event_type_at_link IN ('OPEN', 'ADD', 'REDUCE', 'CLOSE')",
            name="ck_decision_impulse_trade_links_event_type",
        ),
        Index(
            "ix_decision_impulse_trade_links_user_version",
            "user_id",
            "impulse_version_id",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    impulse_version_id = Column(Integer, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    position_event_public_id = Column(String(36), nullable=False)
    trading_position_public_id = Column(String(36), nullable=False)
    account_public_id = Column(String(36), nullable=False)
    event_type_at_link = Column(String(20), nullable=False)
    event_time_at_link = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class DecisionPriceEvaluation(Base):
    """Append-only system daily price evidence evaluation written by the background job."""

    __tablename__ = "decision_price_evaluations"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "user_id",
            name="uq_decision_price_evaluations_owner_graph",
        ),
        UniqueConstraint(
            "impulse_id",
            "kind",
            "inputs_hash",
            name="uq_decision_price_evaluations_inputs",
        ),
        ForeignKeyConstraint(
            ["impulse_id", "user_id"],
            ["decision_impulses.id", "decision_impulses.user_id"],
            name="fk_decision_price_evaluations_impulse_owner",
        ),
        CheckConstraint(
            "impulse_version_no >= 1",
            name="ck_decision_price_evaluations_version_no",
        ),
        CheckConstraint(
            "kind IN ('BETTER_PRICE', 'OUTCOME_7D', 'OUTCOME_30D')",
            name="ck_decision_price_evaluations_kind",
        ),
        CheckConstraint(
            "result IN ('TOUCHED', 'NOT_TOUCHED', 'UP', 'DOWN', 'FLAT', 'UNKNOWN')",
            name="ck_decision_price_evaluations_result",
        ),
        CheckConstraint(
            "algorithm IN ('touch.v1', 'outcome.v1')",
            name="ck_decision_price_evaluations_algorithm",
        ),
        Index(
            "ix_decision_price_evaluations_lookup",
            "user_id",
            "impulse_id",
            "kind",
            "id",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    impulse_id = Column(Integer, nullable=False)
    impulse_version_no = Column(Integer, nullable=False)
    kind = Column(String(16), nullable=False)
    result = Column(String(12), nullable=False)
    reason_code = Column(String(32), nullable=False, default="")
    algorithm = Column(String(16), nullable=False)
    evaluation_snapshot = Column(JSON, nullable=False)
    inputs_hash = Column(String(64), nullable=False)
    job_run_public_id = Column(String(36), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class DecisionManualPrice(Base):
    """Append-only manual price observation or user touch confirmation chain."""

    __tablename__ = "decision_manual_prices"
    __table_args__ = (
        UniqueConstraint(
            "id",
            "user_id",
            name="uq_decision_manual_prices_owner_graph",
        ),
        UniqueConstraint(
            "id",
            "impulse_id",
            "user_id",
            name="uq_decision_manual_prices_impulse_owner_graph",
        ),
        UniqueConstraint(
            "revision_of_id",
            name="uq_decision_manual_prices_revision_of",
        ),
        ForeignKeyConstraint(
            ["impulse_id", "user_id"],
            ["decision_impulses.id", "decision_impulses.user_id"],
            name="fk_decision_manual_prices_impulse_owner",
        ),
        ForeignKeyConstraint(
            ["evaluation_id", "user_id"],
            ["decision_price_evaluations.id", "decision_price_evaluations.user_id"],
            name="fk_decision_manual_prices_evaluation_owner",
        ),
        ForeignKeyConstraint(
            ["revision_of_id", "impulse_id", "user_id"],
            [
                "decision_manual_prices.id",
                "decision_manual_prices.impulse_id",
                "decision_manual_prices.user_id",
            ],
            name="fk_decision_manual_prices_revision_owner",
        ),
        CheckConstraint(
            "kind IN ('PRICE_OBSERVATION', 'TOUCH_CONFIRMATION')",
            name="ck_decision_manual_prices_kind",
        ),
        CheckConstraint(
            "currency IN ('USD', 'HKD', 'USDT')",
            name="ck_decision_manual_prices_currency",
        ),
        CheckConstraint(
            "touch_result IS NULL OR touch_result IN ('TOUCHED', 'NOT_TOUCHED')",
            name="ck_decision_manual_prices_touch_result",
        ),
        CheckConstraint(
            "length(trim(source_note)) > 0",
            name="ck_decision_manual_prices_source_note",
        ),
        CheckConstraint(
            "price IS NULL OR CAST(price AS NUMERIC) > 0",
            name="ck_decision_manual_prices_price_positive",
        ),
        CheckConstraint(
            "(kind = 'PRICE_OBSERVATION' AND price IS NOT NULL AND touch_result IS NULL) "
            "OR (kind = 'TOUCH_CONFIRMATION' AND touch_result IS NOT NULL)",
            name="ck_decision_manual_prices_kind_payload",
        ),
        CheckConstraint(
            "revision_of_id IS NULL OR length(trim(reason)) > 0",
            name="ck_decision_manual_prices_reason",
        ),
        CheckConstraint(
            "withdrawn = false OR revision_of_id IS NOT NULL",
            name="ck_decision_manual_prices_withdrawn",
        ),
        Index(
            "ix_decision_manual_prices_user_impulse",
            "user_id",
            "impulse_id",
            "id",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    impulse_id = Column(Integer, nullable=False)
    kind = Column(String(20), nullable=False)
    observed_date = Column(Date, nullable=False)
    price = Column(ValuationAmount(), nullable=True)
    currency = Column(String(8), nullable=False)
    touch_result = Column(String(12), nullable=True)
    evaluation_id = Column(Integer, nullable=True)
    source_note = Column(String(200), nullable=False)
    revision_of_id = Column(Integer, nullable=True)
    reason = Column(Text, nullable=False, default="")
    withdrawn = Column(Boolean, nullable=False, default=False)
    request_id = Column(String(100), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class WeeklyCheck(Base):
    """Append-only weekly check head row freezing timezone and UTC week bounds."""

    __tablename__ = "weekly_checks"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_weekly_checks_owner_graph"),
        UniqueConstraint("user_id", "week_start", name="uq_weekly_checks_user_week"),
        CheckConstraint("ends_at > starts_at", name="ck_weekly_checks_bounds"),
        Index("ix_weekly_checks_user_week_start", "user_id", "week_start"),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    week_start = Column(Date, nullable=False)
    timezone = Column(String(64), nullable=False)
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)
    request_id = Column(String(100), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ImprovementItem(Base):
    """Append-only head row for a weekly-review improvement item."""

    __tablename__ = "improvement_items"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_improvement_items_owner_graph"),
        ForeignKeyConstraint(
            ["origin_weekly_check_id", "user_id"],
            ["weekly_checks.id", "weekly_checks.user_id"],
            name="fk_improvement_items_weekly_check_owner",
        ),
        Index("ix_improvement_items_user_created", "user_id", "id"),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    origin_weekly_check_id = Column(Integer, nullable=False)
    request_id = Column(String(100), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ImprovementItemVersion(Base):
    """Append-only snapshot version of an improvement item."""

    __tablename__ = "improvement_item_versions"
    __table_args__ = (
        UniqueConstraint(
            "improvement_item_id",
            "version_no",
            name="uq_improvement_item_versions_no",
        ),
        ForeignKeyConstraint(
            ["improvement_item_id", "user_id"],
            ["improvement_items.id", "improvement_items.user_id"],
            name="fk_improvement_item_versions_head_owner",
        ),
        ForeignKeyConstraint(
            ["superseded_by_id", "user_id"],
            ["improvement_items.id", "improvement_items.user_id"],
            name="fk_improvement_item_versions_superseded_owner",
        ),
        CheckConstraint("version_no >= 1", name="ck_improvement_item_versions_no"),
        CheckConstraint(
            "change_kind IN ('CREATE', 'REVISE', 'SUPERSEDE', 'WITHDRAW')",
            name="ck_improvement_item_versions_change_kind",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'SUPERSEDED', 'WITHDRAWN')",
            name="ck_improvement_item_versions_status",
        ),
        CheckConstraint(
            "length(trim(text)) > 0",
            name="ck_improvement_item_versions_text",
        ),
        CheckConstraint(
            "change_kind = 'CREATE' OR length(trim(reason)) > 0",
            name="ck_improvement_item_versions_reason",
        ),
        CheckConstraint(
            "(status = 'SUPERSEDED' AND superseded_by_id IS NOT NULL) "
            "OR (status <> 'SUPERSEDED' AND superseded_by_id IS NULL)",
            name="ck_improvement_item_versions_superseded",
        ),
        Index("ix_improvement_item_versions_user_status", "user_id", "status"),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    improvement_item_id = Column(Integer, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    version_no = Column(Integer, nullable=False)
    change_kind = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False)
    text = Column(String(300), nullable=False)
    reason = Column(Text, nullable=False, default="")
    superseded_by_id = Column(Integer, nullable=True)
    request_id = Column(String(100), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class WeeklyCheckVersion(Base):
    """Append-only snapshot version of a weekly check."""

    __tablename__ = "weekly_check_versions"
    __table_args__ = (
        UniqueConstraint(
            "weekly_check_id",
            "version_no",
            name="uq_weekly_check_versions_no",
        ),
        ForeignKeyConstraint(
            ["weekly_check_id", "user_id"],
            ["weekly_checks.id", "weekly_checks.user_id"],
            name="fk_weekly_check_versions_head_owner",
        ),
        ForeignKeyConstraint(
            ["improvement_id", "user_id"],
            ["improvement_items.id", "improvement_items.user_id"],
            name="fk_weekly_check_versions_improvement_owner",
        ),
        CheckConstraint("version_no >= 1", name="ck_weekly_check_versions_no"),
        CheckConstraint(
            "change_kind IN ('CREATE', 'REVISE', 'WITHDRAW', 'RESTORE')",
            name="ck_weekly_check_versions_change_kind",
        ),
        CheckConstraint(
            "change_kind = 'CREATE' OR length(trim(reason)) > 0",
            name="ck_weekly_check_versions_reason",
        ),
        CheckConstraint(
            "status IN ('COMPLETED', 'WITHDRAWN')",
            name="ck_weekly_check_versions_status",
        ),
        CheckConstraint(
            "completion_mode IN ('FULL', 'QUICK_NO_CHANGE')",
            name="ck_weekly_check_versions_completion_mode",
        ),
        Index(
            "ix_weekly_check_versions_user_check",
            "user_id",
            "weekly_check_id",
            "version_no",
        ),
    )

    id = Column(Integer, primary_key=True)
    public_id = Column(
        String(36),
        nullable=False,
        unique=True,
        default=lambda: str(uuid.uuid4()),
    )
    weekly_check_id = Column(Integer, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    version_no = Column(Integer, nullable=False)
    change_kind = Column(String(16), nullable=False)
    reason = Column(Text, nullable=False, default="")
    status = Column(String(12), nullable=False)
    completion_mode = Column(String(16), nullable=False)
    went_well = Column(String(1000), nullable=False, default="")
    recurring_issue = Column(String(1000), nullable=False, default="")
    improvement_id = Column(Integer, nullable=True)
    summary_snapshot = Column(JSON, nullable=False)
    request_id = Column(String(100), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


_APPEND_ONLY_DECISION_MODELS = (
    DecisionImpulse,
    DecisionImpulseVersion,
    DecisionImpulseTradeLink,
    DecisionPriceEvaluation,
    DecisionManualPrice,
    WeeklyCheck,
    WeeklyCheckVersion,
    ImprovementItem,
    ImprovementItemVersion,
)
_APPEND_ONLY_DECISION_TABLES = frozenset(
    model.__tablename__ for model in _APPEND_ONLY_DECISION_MODELS
)


@event.listens_for(Session, "before_flush")
def _protect_decision_journal_history(session, flush_context, instances) -> None:
    for row in session.dirty.union(session.deleted):
        if isinstance(row, _APPEND_ONLY_DECISION_MODELS) and (
            row in session.deleted
            or session.is_modified(row, include_collections=False)
        ):
            raise ValueError("Decision journal records are append-only")


@event.listens_for(Session, "do_orm_execute")
def _protect_decision_journal_bulk_mutation(orm_execute_state) -> None:
    if not (orm_execute_state.is_update or orm_execute_state.is_delete):
        return
    target_tables: set[str] = set()
    mapper = orm_execute_state.bind_mapper
    if mapper is not None and mapper.local_table is not None:
        target_tables.add(mapper.local_table.name)
    stmt = orm_execute_state.statement
    table = getattr(stmt, "table", None)
    if table is not None and getattr(table, "name", None):
        target_tables.add(table.name)
    if target_tables & _APPEND_ONLY_DECISION_TABLES:
        raise ValueError("Decision journal records are append-only")
