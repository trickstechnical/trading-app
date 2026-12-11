from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.extensions import db

UTC = timezone.utc


def utc_now():
    return datetime.now(UTC)


class Instrument(db.Model):
    __tablename__ = "instruments"

    id = db.Column(db.Integer, primary_key=True)
    symbol = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    exchange = db.Column(db.String(16), nullable=False)
    instrument_type = db.Column(db.String(20), nullable=False)
    tradable = db.Column(db.Boolean, nullable=False, default=True)

    candles = db.relationship(
        "Candle",
        back_populates="instrument",
        cascade="all, delete-orphan",
    )

    option_contracts = db.relationship(
        "OptionContract",
        back_populates="underlying_instrument",
        cascade="all, delete-orphan",
    )


class OptionContract(db.Model):
    __tablename__ = "option_contracts"

    __table_args__ = (
        UniqueConstraint(
            "symbol",
            name="uq_option_contract_symbol",
        ),
        UniqueConstraint(
            "underlying_instrument_id",
            "expiry_date",
            "strike_price",
            "option_type",
            name="uq_option_contract_details",
        ),
        CheckConstraint(
            "option_type IN ('CE', 'PE')",
            name="ck_option_contract_type",
        ),
        CheckConstraint(
            "strike_price > 0",
            name="ck_option_contract_strike",
        ),
        CheckConstraint(
            "lot_size > 0",
            name="ck_option_contract_lot_size",
        ),
        CheckConstraint(
            "tick_size > 0",
            name="ck_option_contract_tick_size",
        ),
        Index(
            "ix_option_contract_underlying_expiry",
            "underlying_instrument_id",
            "expiry_date",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)

    # Full FYERS trading symbol
    symbol = db.Column(
        db.String(100),
        nullable=False,
    )

    # Links to the underlying stock, e.g. NSE:SBIN-EQ
    underlying_instrument_id = db.Column(
        db.Integer,
        ForeignKey("instruments.id", ondelete="CASCADE"),
        nullable=False,
    )

    exchange = db.Column(
        db.String(16),
        nullable=False,
        default="NSE",
    )

    expiry_date = db.Column(
        Date,
        nullable=False,
    )

    strike_price = db.Column(
        Numeric(14, 4),
        nullable=False,
    )

    option_type = db.Column(
        String(2),
        nullable=False,
    )

    lot_size = db.Column(
        Integer,
        nullable=False,
    )

    tick_size = db.Column(
        Numeric(10, 4),
        nullable=False,
    )

    tradable = db.Column(
        db.Boolean,
        nullable=False,
        default=True,
    )

    created_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    updated_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    underlying_instrument = relationship(
        "Instrument",
        back_populates="option_contracts",
    )


class Candle(db.Model):
    __tablename__ = "candles"

    id = db.Column(db.BigInteger, primary_key=True)

    instrument_id = db.Column(
        db.Integer,
        db.ForeignKey("instruments.id", ondelete="CASCADE"),
        nullable=False,
    )

    timestamp = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
    )

    interval = db.Column(
        db.String(8),
        nullable=False,
        default="5m",
    )

    open = db.Column(db.Float, nullable=False)
    high = db.Column(db.Float, nullable=False)
    low = db.Column(db.Float, nullable=False)
    close = db.Column(db.Float, nullable=False)
    volume = db.Column(db.Float, nullable=False)

    instrument = db.relationship(
        "Instrument",
        back_populates="candles",
    )

    __table_args__ = (
        db.UniqueConstraint(
            "instrument_id",
            "timestamp",
            "interval",
            name="uq_candle_instrument_time_interval",
        ),
        db.Index(
            "ix_candles_instrument_interval_timestamp",
            "instrument_id",
            "interval",
            "timestamp",
        ),
    )


class Signal(db.Model):
    __tablename__ = "signals"

    id = db.Column(db.Integer, primary_key=True)

    instrument_id = db.Column(
        db.Integer,
        db.ForeignKey("instruments.id"),
        nullable=False,
    )

    candle_timestamp = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
    )

    action = db.Column(db.String(10), nullable=False)
    reason = db.Column(db.Text, nullable=False)

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=utc_now,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "instrument_id",
            "candle_timestamp",
            name="uq_signal_instrument_candle",
        ),
    )


class PaperAccount(db.Model):
    __tablename__ = "paper_accounts"

    id = db.Column(Integer, primary_key=True)
    name = db.Column(String(100), nullable=False, unique=True)

    initial_balance = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=100000,
    )

    balance = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=100000,
    )

    created_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    positions = relationship(
        "PaperPosition",
        back_populates="account",
    )

    orders = relationship(
        "PaperOrder",
        back_populates="account",
    )

    options_positions = relationship(
        "OptionsPaperPosition",
        back_populates="account",
    )

    options_orders = relationship(
        "OptionsPaperOrder",
        back_populates="account",
    )


class PaperPosition(db.Model):
    __tablename__ = "paper_positions"

    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "instrument_id",
            name="uq_paper_position_account_instrument",
        ),
        CheckConstraint(
            "quantity >= 0",
            name="ck_paper_position_quantity",
        ),
    )

    id = db.Column(Integer, primary_key=True)

    account_id = db.Column(
        Integer,
        ForeignKey("paper_accounts.id"),
        nullable=False,
    )

    instrument_id = db.Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    entry_charges = db.Column(
        db.Numeric(14, 2),
        nullable=False,
        default=0,
    )

    total_entry_value = db.Column(
        db.Numeric(14, 2),
        nullable=False,
        default=0,
    )

    quantity = db.Column(Integer, nullable=False, default=0)

    average_price = db.Column(
        Numeric(14, 2),
        nullable=False,
    )

    stop_loss = db.Column(Numeric(14, 2), nullable=True)
    target_price = db.Column(Numeric(14, 2), nullable=True)

    updated_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    account = relationship(
        "PaperAccount",
        back_populates="positions",
    )

    instrument = relationship("Instrument")


class PaperOrder(db.Model):
    __tablename__ = "paper_orders"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_paper_order_quantity",
        ),
        CheckConstraint(
            "side IN ('BUY', 'SELL')",
            name="ck_paper_order_side",
        ),
    )

    id = db.Column(Integer, primary_key=True)

    account_id = db.Column(
        Integer,
        ForeignKey("paper_accounts.id"),
        nullable=False,
    )

    instrument_id = db.Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    side = db.Column(String(4), nullable=False)
    quantity = db.Column(Integer, nullable=False)
    price = db.Column(Numeric(14, 2), nullable=False)
    total_value = db.Column(Numeric(14, 2), nullable=False)

    status = db.Column(
        String(20),
        nullable=False,
        default="FILLED",
    )

    order_type = db.Column(
        String(20),
        nullable=False,
        default="MARKET",
    )

    created_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    charges = db.Column(
        db.Numeric(14, 2),
        nullable=False,
        default=0,
    )

    account = relationship(
        "PaperAccount",
        back_populates="orders",
    )

    instrument = relationship("Instrument")


class PaperTrade(db.Model):
    """A completed or partially completed SELL execution."""

    __tablename__ = "paper_trades"

    id = db.Column(Integer, primary_key=True)

    account_id = db.Column(
        Integer,
        ForeignKey("paper_accounts.id"),
        nullable=False,
    )

    instrument_id = db.Column(
        Integer,
        ForeignKey("instruments.id"),
        nullable=False,
    )

    order_id = db.Column(
        db.Integer,
        db.ForeignKey("paper_orders.id"),
        nullable=False,
        unique=True,
    )

    entry_charges = db.Column(
        db.Numeric(14, 2),
        nullable=False,
        default=0,
    )

    exit_charges = db.Column(
        db.Numeric(14, 2),
        nullable=False,
        default=0,
    )

    gross_pnl = db.Column(
        db.Numeric(14, 2),
        nullable=False,
        default=0,
    )

    net_pnl = db.Column(
        db.Numeric(14, 2),
        nullable=False,
        default=0,
    )

    quantity = db.Column(Integer, nullable=False)
    entry_price = db.Column(Numeric(14, 2), nullable=False)
    exit_price = db.Column(Numeric(14, 2), nullable=False)

    realized_pnl = db.Column(
        Numeric(14, 2),
        nullable=False,
    )

    exit_reason = db.Column(
        String(30),
        nullable=False,
        default="MANUAL",
    )

    created_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    instrument = db.relationship("Instrument")


class OptionsPaperPosition(db.Model):
    __tablename__ = "options_paper_positions"

    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "option_contract_id",
            name="uq_options_position_account_contract",
        ),
        CheckConstraint(
            "quantity > 0",
            name="ck_options_position_quantity",
        ),
        CheckConstraint(
            "average_price > 0",
            name="ck_options_position_average_price",
        ),
    )

    id = db.Column(Integer, primary_key=True)

    account_id = db.Column(
        Integer,
        ForeignKey("paper_accounts.id"),
        nullable=False,
    )

    option_contract_id = db.Column(
        Integer,
        ForeignKey("option_contracts.id"),
        nullable=False,
    )

    quantity = db.Column(Integer, nullable=False)

    average_price = db.Column(
        Numeric(14, 2),
        nullable=False,
    )

    total_entry_value = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=0,
    )

    entry_charges = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=0,
    )

    stop_loss = db.Column(Numeric(14, 2), nullable=True)
    target_price = db.Column(Numeric(14, 2), nullable=True)

    updated_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    account = relationship(
        "PaperAccount",
        back_populates="options_positions",
    )

    option_contract = relationship("OptionContract")


class OptionsPaperOrder(db.Model):
    __tablename__ = "options_paper_orders"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_options_order_quantity",
        ),
        CheckConstraint(
            "side IN ('BUY', 'SELL')",
            name="ck_options_order_side",
        ),
        CheckConstraint(
            "price > 0",
            name="ck_options_order_price",
        ),
    )

    id = db.Column(Integer, primary_key=True)

    account_id = db.Column(
        Integer,
        ForeignKey("paper_accounts.id"),
        nullable=False,
    )

    option_contract_id = db.Column(
        Integer,
        ForeignKey("option_contracts.id"),
        nullable=False,
    )

    side = db.Column(String(4), nullable=False)
    quantity = db.Column(Integer, nullable=False)

    price = db.Column(Numeric(14, 2), nullable=False)
    total_value = db.Column(Numeric(14, 2), nullable=False)

    charges = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=0,
    )

    status = db.Column(
        String(20),
        nullable=False,
        default="FILLED",
    )

    order_type = db.Column(
        String(20),
        nullable=False,
        default="MARKET",
    )

    created_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    account = relationship(
        "PaperAccount",
        back_populates="options_orders",
    )

    option_contract = relationship("OptionContract")


class OptionsPaperTrade(db.Model):
    __tablename__ = "options_paper_trades"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_options_trade_quantity",
        ),
    )

    id = db.Column(Integer, primary_key=True)

    account_id = db.Column(
        Integer,
        ForeignKey("paper_accounts.id"),
        nullable=False,
    )

    option_contract_id = db.Column(
        Integer,
        ForeignKey("option_contracts.id"),
        nullable=False,
    )

    order_id = db.Column(
        Integer,
        ForeignKey("options_paper_orders.id"),
        nullable=False,
        unique=True,
    )

    quantity = db.Column(Integer, nullable=False)

    entry_price = db.Column(Numeric(14, 2), nullable=False)
    exit_price = db.Column(Numeric(14, 2), nullable=False)

    entry_charges = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=0,
    )

    exit_charges = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=0,
    )

    gross_pnl = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=0,
    )

    net_pnl = db.Column(
        Numeric(14, 2),
        nullable=False,
        default=0,
    )

    realized_pnl = db.Column(
        Numeric(14, 2),
        nullable=False,
    )

    exit_reason = db.Column(
        String(30),
        nullable=False,
        default="MANUAL",
    )

    created_at = db.Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    option_contract = relationship("OptionContract")
    order = relationship("OptionsPaperOrder")

## options candle model
class OptionCandle(db.Model):
    __tablename__ = "option_candles"

    id = db.Column(db.BigInteger, primary_key=True)

    option_contract_id = db.Column(
        db.Integer,
        db.ForeignKey("option_contracts.id", ondelete="CASCADE"),
        nullable=False,
    )

    timestamp = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
    )

    interval = db.Column(
        db.String(8),
        nullable=False,
        default="5m",
    )

    open = db.Column(db.Float, nullable=False)
    high = db.Column(db.Float, nullable=False)
    low = db.Column(db.Float, nullable=False)
    close = db.Column(db.Float, nullable=False)
    volume = db.Column(db.Float, nullable=False)

    option_contract = db.relationship(
        "OptionContract",
        backref=db.backref(
            "candles",
            cascade="all, delete-orphan",
        ),
    )

    __table_args__ = (
        db.UniqueConstraint(
            "option_contract_id",
            "timestamp",
            "interval",
            name="uq_option_candle_contract_time_interval",
        ),
        db.Index(
            "ix_option_candles_contract_interval_timestamp",
            "option_contract_id",
            "interval",
            "timestamp",
        ),
    )


class OptionMarketSnapshot(db.Model):
    """
    Stores the latest available market quote for each option contract.

    One row per option contract, updated as new WebSocket quotes arrive.
    """

    __tablename__ = "option_market_snapshots"

    id = db.Column(db.BigInteger, primary_key=True)

    option_contract_id = db.Column(
        db.Integer,
        db.ForeignKey("option_contracts.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )

    timestamp = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
    )

    # Last traded price
    ltp = db.Column(db.Float, nullable=True)

    # Daily trading information
    volume_traded_today = db.Column(db.BigInteger, nullable=True)
    last_traded_qty = db.Column(db.BigInteger, nullable=True)
    avg_trade_price = db.Column(db.Float, nullable=True)

    # Best bid and ask
    bid_price = db.Column(db.Float, nullable=True)
    ask_price = db.Column(db.Float, nullable=True)
    bid_size = db.Column(db.BigInteger, nullable=True)
    ask_size = db.Column(db.BigInteger, nullable=True)

    # Total market buy/sell quantities
    total_buy_qty = db.Column(db.BigInteger, nullable=True)
    total_sell_qty = db.Column(db.BigInteger, nullable=True)

    # Daily price statistics
    open_price = db.Column(db.Float, nullable=True)
    high_price = db.Column(db.Float, nullable=True)
    low_price = db.Column(db.Float, nullable=True)
    prev_close_price = db.Column(db.Float, nullable=True)

    # Optional fields: populated only when supplied by the data source
    open_interest = db.Column(db.BigInteger, nullable=True)
    implied_volatility = db.Column(db.Float, nullable=True)

    option_contract = db.relationship(
        "OptionContract",
        backref=db.backref(
            "market_snapshot",
            uselist=False,
            cascade="all, delete-orphan",
        ),
    )

    __table_args__ = (
        db.Index(
            "ix_option_market_snapshots_timestamp",
            "timestamp",
        ),
    )
