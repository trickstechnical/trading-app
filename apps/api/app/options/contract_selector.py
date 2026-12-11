from __future__ import annotations

from datetime import date, datetime
from math import isfinite
from typing import Any
from zoneinfo import ZoneInfo

from app.models import Instrument, OptionContract


INDIA_TZ = ZoneInfo("Asia/Kolkata")


def select_atm_option_contract(
    underlying_instrument_id: int,
    option_type: str,
    underlying_price: float,
    as_of: date | datetime | None = None,
) -> dict[str, Any]:
    """
    Select the nearest available ATM option contract.

    Selection rules:
    1. Underlying must exist.
    2. Option type must be CE or PE.
    3. Contract must be tradable.
    4. Expiry must be today or later.
    5. Select the nearest available expiry.
    6. Select the strike closest to underlying price.

    This function selects a contract only. It does not generate
    a signal or place an order.
    """

    option_type = option_type.upper().strip()

    if option_type not in {"CE", "PE"}:
        return {
            "status": "invalid_option_type",
            "reason": "option_type must be CE or PE",
        }

    try:
        price = float(underlying_price)
    except (TypeError, ValueError):
        return {
            "status": "invalid_underlying_price",
            "reason": "Underlying price must be numeric",
        }

    if not isfinite(price) or price <= 0:
        return {
            "status": "invalid_underlying_price",
            "reason": "Underlying price must be positive and finite",
        }

    if as_of is None:
        current_date = datetime.now(INDIA_TZ).date()
    elif isinstance(as_of, datetime):
        if as_of.tzinfo is None:
            as_of = as_of.replace(tzinfo=INDIA_TZ)

        current_date = as_of.astimezone(INDIA_TZ).date()
    else:
        current_date = as_of

    underlying = Instrument.query.get(underlying_instrument_id)

    if underlying is None:
        return {
            "status": "underlying_not_found",
            "reason": "Underlying instrument does not exist",
        }

    eligible_contracts = OptionContract.query.filter(
        OptionContract.underlying_instrument_id == underlying_instrument_id,
        OptionContract.tradable.is_(True),
        OptionContract.option_type == option_type,
        OptionContract.expiry_date >= current_date,
    ).all()

    if not eligible_contracts:
        return {
            "status": "no_eligible_contracts",
            "reason": (f"No tradable {option_type} contracts found for {underlying.symbol}"),
        }

    # Select the nearest available expiry.
    nearest_expiry = min(contract.expiry_date for contract in eligible_contracts)

    expiry_contracts = [
        contract for contract in eligible_contracts if contract.expiry_date == nearest_expiry
    ]

    # Select the closest strike.
    # If two strikes are equally close, prefer the lower strike.
    selected_contract = min(
        expiry_contracts,
        key=lambda contract: (
            abs(float(contract.strike_price) - price),
            float(contract.strike_price),
        ),
    )

    strike = float(selected_contract.strike_price)

    return {
        "status": "selected",
        "underlying": underlying.symbol,
        "underlying_price": price,
        "option_type": option_type,
        "expiry": selected_contract.expiry_date,
        "strike": strike,
        "strike_distance": abs(strike - price),
        "contract_id": selected_contract.id,
        "contract_symbol": selected_contract.symbol,
        "lot_size": selected_contract.lot_size,
        "tick_size": float(selected_contract.tick_size),
        "contract": selected_contract,
    }
