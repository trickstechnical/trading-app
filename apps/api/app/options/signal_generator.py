
from __future__ import annotations

from datetime import datetime
from decimal import (
    Decimal,
    ROUND_CEILING,
    ROUND_FLOOR,
    ROUND_HALF_UP,
)
from typing import Any
from zoneinfo import ZoneInfo

from app.models import Candle, PaperAccount
from app.options.contract_selector import select_atm_option_contract
from app.options.risk_manager import calculate_option_position_size
from app.options.signal_engine import (
    DEFAULT_ML_THRESHOLD,
    is_candle_fresh,
    is_market_open,
    score_option_contract,
    validate_option_market_data,
)
from app.options.trend_engine import analyze_underlying_trend


INDIA_TZ = ZoneInfo("Asia/Kolkata")

STOP_LOSS_ATR_MULTIPLIER = 1.0
TARGET_ATR_MULTIPLIER = 2.0
PAPER_ACCOUNT_ID = 1


def round_price_to_tick(
    price: float,
    tick_size: float,
    rounding: str = "nearest",
) -> float:
    price_decimal = Decimal(str(price))
    tick_decimal = Decimal(str(tick_size))

    if tick_decimal <= 0:
        raise ValueError("Tick size must be positive")

    rounding_modes = {
        "up": ROUND_CEILING,
        "down": ROUND_FLOOR,
        "nearest": ROUND_HALF_UP,
    }

    if rounding not in rounding_modes:
        raise ValueError("Invalid rounding mode")

    ticks = (price_decimal / tick_decimal).to_integral_value(
        rounding=rounding_modes[rounding]
    )

    return float(ticks * tick_decimal)


def generate_option_signal(
    underlying_instrument_id: int,
    now: datetime | None = None,
    ml_threshold: float = DEFAULT_ML_THRESHOLD,
) -> dict[str, Any]:
    """
    Generate an options buying signal candidate.

    An approved signal includes whole-lot position sizing based on
    available paper-account cash and the configured risk budget.

    This function does not lock/debit the account, persist signals,
    or place orders. The paper-order service must recheck balance
    under an account row lock before executing an entry.
    """

    current = now or datetime.now(INDIA_TZ)

    if current.tzinfo is None:
        current = current.replace(tzinfo=INDIA_TZ)
    else:
        current = current.astimezone(INDIA_TZ)

    if not is_market_open(current):
        return {
            "status": "no_signal",
            "stage": "market_session",
            "reason": "NSE market is currently closed",
        }

    underlying_candle = (
        Candle.query.filter_by(
            instrument_id=underlying_instrument_id,
            interval="5m",
        )
        .order_by(Candle.timestamp.desc())
        .first()
    )

    if underlying_candle is None:
        return {
            "status": "rejected",
            "stage": "market_data",
            "reason": "Underlying candle is unavailable",
        }

    if not is_candle_fresh(underlying_candle.timestamp, current):
        return {
            "status": "rejected",
            "stage": "market_data",
            "reason": "Underlying candle is stale",
            "underlying_candle_timestamp": underlying_candle.timestamp,
        }

    # 1. Analyze underlying direction.
    trend = analyze_underlying_trend(underlying_instrument_id)

    print(
    "[OPTIONS TREND DEBUG]",
    {
        "underlying_instrument_id": underlying_instrument_id,
        "trend": trend,
    },
    flush=True,
)

    if trend["status"] != "analyzed":
        return {
            "status": "rejected",
            "stage": "trend",
            "reason": trend.get("reason", "Trend analysis failed"),
            "trend": trend,
        }

    direction = trend["direction"]

    if direction == "NEUTRAL":
        return {
            "status": "no_signal",
            "stage": "trend",
            "reason": "Underlying trend is neutral",
            "trend": trend,
            "trend_scores": trend.get("trend_scores"),
        }

    option_type = trend["option_type"]
    underlying_price = float(underlying_candle.close)

    # 2. Select the nearest expiry and ATM strike.
    selection = select_atm_option_contract(
        underlying_instrument_id=underlying_instrument_id,
        option_type=option_type,
        underlying_price=underlying_price,
        as_of=current.date(),
    )

    if selection["status"] != "selected":
        return {
            "status": "rejected",
            "stage": "contract_selection",
            "reason": selection.get("reason", "Contract selection failed"),
            "selection": selection,
        }

    contract_id = selection["contract_id"]
    tick_size = float(selection["tick_size"])
    lot_size = selection["lot_size"]

    if tick_size <= 0:
        return {
            "status": "rejected",
            "stage": "risk",
            "reason": "Invalid contract tick size",
        }

    # 3. Validate underlying candle, option candle and quote freshness.
    market_data = validate_option_market_data(
        option_contract_id=contract_id,
        now=current,
    )

    if not market_data["is_valid"]:
        return {
            "status": "rejected",
            "stage": "market_data",
            "reason": "Market data validation failed",
            "details": market_data,
            "trend": trend,
            "selection": selection,
        }

    # 4. Score the option using the trained ML model.
    ml_result = score_option_contract(
        option_contract_id=contract_id,
        threshold=ml_threshold,
    )

    if ml_result is None:
        return {
            "status": "rejected",
            "stage": "ml",
            "reason": "Option features are missing or unreliable",
            "trend": trend,
            "selection": selection,
        }

    if not ml_result["passes_threshold"]:
        return {
            "status": "no_signal",
            "stage": "ml",
            "reason": "ML probability is below the configured threshold",
            "probability": ml_result["probability"],
            "threshold": ml_threshold,
            "trend": trend,
            "selection": selection,
        }

    # 5. Calculate tick-aligned paper-trading levels.
    option_atr = float(ml_result["features"]["atr_14"])
    raw_entry = float(market_data["quote"]["ask"])

    if option_atr <= 0 or raw_entry <= 0:
        return {
            "status": "rejected",
            "stage": "risk",
            "reason": "Invalid option ATR or entry price",
        }

    raw_stop = raw_entry - STOP_LOSS_ATR_MULTIPLIER * option_atr
    raw_target = raw_entry + TARGET_ATR_MULTIPLIER * option_atr

    entry_price = round_price_to_tick(
        raw_entry, tick_size, "up"
    )
    stop_loss = round_price_to_tick(
        raw_stop, tick_size, "down"
    )
    target = round_price_to_tick(
        raw_target, tick_size, "up"
    )

    if stop_loss <= 0 or stop_loss >= entry_price:
        return {
            "status": "rejected",
            "stage": "risk",
            "reason": "Invalid stop-loss after tick rounding",
        }

    if target <= entry_price:
        return {
            "status": "rejected",
            "stage": "risk",
            "reason": "Invalid target after tick rounding",
        }

    risk_per_unit = entry_price - stop_loss
    reward_per_unit = target - entry_price
    risk_reward_ratio = reward_per_unit / risk_per_unit

    # 6. Read available paper cash.
    # Do not lock or debit here; this is signal generation only.
    account = PaperAccount.query.filter_by(
        id=PAPER_ACCOUNT_ID
    ).first()

    if account is None:
        return {
            "status": "rejected",
            "stage": "position_sizing",
            "reason": "Paper account is not initialized",
        }

    available_balance = Decimal(str(account.balance))

    # 7. Calculate affordable whole-lot quantity.
    position_size = calculate_option_position_size(
        entry_price=Decimal(str(entry_price)),
        stop_loss=Decimal(str(stop_loss)),
        lot_size=lot_size,
        available_balance=available_balance,
    )

    if position_size["status"] != "approved":
        return {
            "status": "no_signal",
            "stage": "position_sizing",
            "reason": position_size["reason"],
            "position_size": position_size,
            "trend": trend,
            "selection": selection,
            "ml_probability": ml_result["probability"],
        }

    # 8. Return the approved signal candidate.
    return {
        "status": "signal_ready",
        "signal": {
            "underlying_instrument_id": underlying_instrument_id,
            "underlying_price": underlying_price,
            "direction": direction,
            "option_type": option_type,
            "contract_id": contract_id,
            "contract_symbol": selection["contract_symbol"],
            "expiry": selection["expiry"],
            "strike": selection["strike"],
            "lot_size": lot_size,
            "tick_size": tick_size,
            "entry_price": entry_price,
            "stop_loss": stop_loss,
            "target": target,
            "option_atr": option_atr,
            "risk_per_unit": risk_per_unit,
            "reward_per_unit": reward_per_unit,
            "risk_reward_ratio": risk_reward_ratio,
            "lots": position_size["lots"],
            "quantity": position_size["quantity"],
            "entry_value": float(position_size["entry_value"]),
            "entry_charges": float(position_size["entry_charges"]),
            "estimated_exit_charges": float(
                position_size["estimated_exit_charges"]
            ),
            "required_capital": float(position_size["required_capital"]),
            "planned_loss": float(position_size["planned_loss"]),
            "risk_budget": float(position_size["risk_budget"]),
            "available_balance": float(position_size["available_balance"]),
            "remaining_balance": float(position_size["remaining_balance"]),
            "ml_probability": ml_result["probability"],
            "ml_threshold": ml_threshold,
            "trend": trend,
            "option_features": ml_result["features"],
            "quote": market_data["quote"],
            "option_candle_timestamp": ml_result["timestamp"],
        },
    }
