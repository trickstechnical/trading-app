from __future__ import annotations

from functools import lru_cache
from math import isfinite
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

from app.options.features import generate_option_features
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.models import (
    Candle,
    Instrument,
    OptionCandle,
    OptionContract,
    OptionMarketSnapshot,
)
from app import db

BASE_DIR = Path(__file__).resolve().parents[2]

MODEL_PATH = (
    BASE_DIR / "data" / "ml" / "expanded_20261207" / "models" / "options_reduced_hgb.joblib"
)

DEFAULT_ML_THRESHOLD = 0.55
INDIA_TZ = ZoneInfo("Asia/Kolkata")

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)

CANDLE_DURATION = timedelta(minutes=5)
MAX_CANDLE_AGE = timedelta(minutes=10)
MAX_QUOTE_AGE = timedelta(seconds=90)
MAX_BID_ASK_SPREAD_PCT = 2.0


@lru_cache(maxsize=1)
def load_option_model() -> tuple[Any, list[str]]:
    """
    Load the trained options model and its feature list.
    The artifact is cached after the first successful load.
    """

    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Options ML model not found: {MODEL_PATH}")

    artifact = joblib.load(MODEL_PATH)

    if not isinstance(artifact, dict):
        raise ValueError("Invalid options ML model artifact")

    model = artifact.get("model")
    features = artifact.get("features")

    if model is None or not isinstance(features, list) or not features:
        raise ValueError("Model artifact is missing model or features")

    if not hasattr(model, "predict_proba"):
        raise ValueError("Options model does not support predict_proba")

    return model, features


def score_option_contract(
    option_contract_id: int,
    threshold: float = DEFAULT_ML_THRESHOLD,
) -> dict[str, Any] | None:
    """
    Score the latest completed option candle using the trained model.

    Returns None when the latest feature row is unsuitable.
    """

    if not 0 < threshold < 1:
        raise ValueError("threshold must be between 0 and 1")

    feature_rows = generate_option_features(option_contract_id)

    if not feature_rows:
        return None

    latest = feature_rows[-1]

    # Non-flat candles with zero volume are unreliable.
    if latest["is_nonflat_zero_volume"]:
        return None

    model, feature_names = load_option_model()

    missing_features = [name for name in feature_names if name not in latest]

    if missing_features:
        raise ValueError(f"Missing model features: {missing_features}")

    values = {}

    for name in feature_names:
        value = latest[name]

        if value is None or not isfinite(float(value)):
            return None

        values[name] = float(value)

    # Preserve the exact feature order used during training.
    model_input = pd.DataFrame(
        [[values[name] for name in feature_names]],
        columns=feature_names,
    )

    probability = float(model.predict_proba(model_input)[0][1])

    return {
        "option_contract_id": option_contract_id,
        "timestamp": latest["timestamp"],
        "probability": probability,
        "threshold": threshold,
        "passes_threshold": probability >= threshold,
        "features": values,
        "volume_quality": latest["volume_quality"],
    }


def _to_ist(value: datetime) -> datetime:
    """Normalize a datetime to Asia/Kolkata."""
    if value.tzinfo is None:
        return value.replace(tzinfo=INDIA_TZ)

    return value.astimezone(INDIA_TZ)


def is_market_open(now: datetime | None = None) -> bool:
    """Check NSE weekday trading hours (holiday calendar not included)."""
    current = _to_ist(now or datetime.now(INDIA_TZ))

    return current.weekday() < 5 and MARKET_OPEN <= current.time() < MARKET_CLOSE


def is_candle_fresh(
    timestamp: datetime | None,
    now: datetime,
) -> bool:
    """
    Check freshness of a completed 5-minute candle.

    Candle timestamps represent the start of the 5-minute interval.
    """
    if timestamp is None:
        return False

    current = _to_ist(now)
    candle_time = _to_ist(timestamp)
    candle_close_time = candle_time + CANDLE_DURATION

    age = current - candle_close_time

    return timedelta(0) <= age <= MAX_CANDLE_AGE


def is_quote_fresh(
    timestamp: datetime | None,
    now: datetime,
) -> bool:
    """Check whether the option quote is no more than 90 seconds old."""
    if timestamp is None:
        return False

    current = _to_ist(now)
    quote_time = _to_ist(timestamp)

    age = current - quote_time

    return timedelta(0) <= age <= MAX_QUOTE_AGE


def validate_market_data_freshness(
    underlying_candle_timestamp: datetime | None,
    option_candle_timestamp: datetime | None,
    snapshot_timestamp: datetime | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate market session, candle freshness and quote freshness."""

    current = _to_ist(now or datetime.now(INDIA_TZ))

    if not is_market_open(current):
        return {
            "is_valid": False,
            "status": "market_closed",
            "reasons": ["NSE market is currently closed"],
        }

    reasons = []

    if not is_candle_fresh(underlying_candle_timestamp, current):
        reasons.append("Underlying candle is missing or stale")

    if not is_candle_fresh(option_candle_timestamp, current):
        reasons.append("Option candle is missing or stale")

    if not is_quote_fresh(snapshot_timestamp, current):
        reasons.append("Option quote is missing or stale")

    return {
        "is_valid": not reasons,
        "status": "valid" if not reasons else "stale_market_data",
        "reasons": reasons,
    }


def validate_option_market_data(
    option_contract_id: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    Load the latest underlying candle, option candle and quote,
    then validate freshness and quote quality.
    """

    current = _to_ist(now or datetime.now(INDIA_TZ))

    if not is_market_open(current):
        return {
            "is_valid": False,
            "status": "market_closed",
            "reasons": ["NSE market is currently closed"],
        }

    contract = db.session.get(OptionContract, option_contract_id)

    if contract is None:
        return {
            "is_valid": False,
            "status": "contract_not_found",
            "reasons": ["Option contract does not exist"],
        }

    underlying = db.session.get(
        Instrument,
        contract.underlying_instrument_id,
    )

    if underlying is None:
        return {
            "is_valid": False,
            "status": "underlying_not_found",
            "reasons": ["Underlying instrument does not exist"],
        }

    underlying_candle = (
        Candle.query.filter_by(
            instrument_id=underlying.id,
            interval="5m",
        )
        .order_by(Candle.timestamp.desc())
        .first()
    )

    option_candle = (
        OptionCandle.query.filter_by(
            option_contract_id=contract.id,
            interval="5m",
        )
        .order_by(OptionCandle.timestamp.desc())
        .first()
    )

    snapshot = OptionMarketSnapshot.query.filter_by(option_contract_id=contract.id).first()

    underlying_timestamp = underlying_candle.timestamp if underlying_candle else None
    option_timestamp = option_candle.timestamp if option_candle else None
    snapshot_timestamp = snapshot.timestamp if snapshot else None

    freshness = validate_market_data_freshness(
        underlying_candle_timestamp=underlying_timestamp,
        option_candle_timestamp=option_timestamp,
        snapshot_timestamp=snapshot_timestamp,
        now=current,
    )

    reasons = list(freshness["reasons"])

    bid = float(snapshot.bid_price or 0) if snapshot else 0
    ask = float(snapshot.ask_price or 0) if snapshot else 0
    bid_size = int(snapshot.bid_size or 0) if snapshot else 0
    ask_size = int(snapshot.ask_size or 0) if snapshot else 0
    ltp = float(snapshot.ltp or 0) if snapshot else 0

    spread_pct = None

    if snapshot is None:
        reasons.append("Option market snapshot is missing")
    else:
        if bid <= 0 or ask <= 0:
            reasons.append("Invalid bid or ask price")

        if ask < bid:
            reasons.append("Ask price is below bid price")

        if bid_size <= 0 or ask_size <= 0:
            reasons.append("Bid or ask quantity is unavailable")

        if ltp <= 0:
            reasons.append("Last traded price is unavailable")

        if bid > 0 and ask > 0 and ask >= bid:
            midpoint = (bid + ask) / 2

            spread_pct = ((ask - bid) / midpoint) * 100

            if spread_pct > MAX_BID_ASK_SPREAD_PCT:
                reasons.append(f"Bid/ask spread too wide: {spread_pct:.2f}%")

    return {
        "is_valid": not reasons,
        "status": "valid" if not reasons else "invalid_market_data",
        "reasons": reasons,
        "contract": contract.symbol,
        "underlying": underlying.symbol,
        "underlying_candle_timestamp": underlying_timestamp,
        "option_candle_timestamp": option_timestamp,
        "snapshot_timestamp": snapshot_timestamp,
        "quote": {
            "ltp": ltp,
            "bid": bid,
            "ask": ask,
            "bid_size": bid_size,
            "ask_size": ask_size,
            "spread_pct": spread_pct,
        },
    }
