
from decimal import Decimal, ROUND_FLOOR

from app.options.charges import calculate_options_charges


DEFAULT_RISK_BUDGET = Decimal("1000.00")


def _decimal(value) -> Decimal:
    return Decimal(str(value))


def _floor_lots(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_FLOOR))


def calculate_option_position_size(
    entry_price: Decimal,
    stop_loss: Decimal,
    lot_size: int,
    available_balance: Decimal,
    risk_budget: Decimal = DEFAULT_RISK_BUDGET,
) -> dict:
    """
    Calculate whole-lot options position size.

    Planned loss includes:
      - Entry-to-stop-loss premium difference.
      - Estimated BUY charges.
      - Estimated SELL charges at the stop-loss price.

    Required capital includes:
      - Entry premium.
      - Estimated BUY charges.

    This is a planned-risk estimate, not a guaranteed maximum loss.
    """

    entry_price = _decimal(entry_price)
    stop_loss = _decimal(stop_loss)
    available_balance = _decimal(available_balance)
    risk_budget = _decimal(risk_budget)

    if entry_price <= 0:
        raise ValueError("Entry price must be positive")

    if stop_loss <= 0 or stop_loss >= entry_price:
        raise ValueError("Stop-loss must be positive and below entry price")

    if (
        isinstance(lot_size, bool)
        or not isinstance(lot_size, int)
        or lot_size <= 0
    ):
        raise ValueError("Lot size must be a positive integer")

    if available_balance < 0:
        raise ValueError("Available balance cannot be negative")

    if risk_budget <= 0:
        raise ValueError("Risk budget must be positive")

    risk_per_unit = entry_price - stop_loss
    capital_per_lot = entry_price * lot_size
    price_risk_per_lot = risk_per_unit * lot_size

    max_lots_by_capital = _floor_lots(
        available_balance / capital_per_lot
    )

    max_lots_by_risk = _floor_lots(
        risk_budget / price_risk_per_lot
    )

    candidate_lots = min(
        max_lots_by_capital,
        max_lots_by_risk,
    )

    for lots in range(candidate_lots, 0, -1):
        quantity = lots * lot_size

        buy_charges = calculate_options_charges(
            price=entry_price,
            quantity=quantity,
            side="BUY",
        )["total_charges"]

        sell_charges = calculate_options_charges(
            price=stop_loss,
            quantity=quantity,
            side="SELL",
        )["total_charges"]

        entry_value = entry_price * quantity
        required_capital = entry_value + buy_charges

        planned_price_loss = risk_per_unit * quantity

        planned_loss = (
            planned_price_loss
            + buy_charges
            + sell_charges
        )

        if (
            required_capital <= available_balance
            and planned_loss <= risk_budget
        ):
            return {
                "status": "approved",
                "lots": lots,
                "quantity": quantity,
                "lot_size": lot_size,
                "entry_price": entry_price,
                "stop_loss": stop_loss,
                "risk_per_unit": risk_per_unit,
                "price_risk": planned_price_loss,
                "entry_value": entry_value,
                "entry_charges": buy_charges,
                "estimated_exit_charges": sell_charges,
                "required_capital": required_capital,
                "planned_loss": planned_loss,
                "risk_budget": risk_budget,
                "available_balance": available_balance,
                "remaining_balance": (
                    available_balance - required_capital
                ),
                "max_lots_by_risk": max_lots_by_risk,
                "max_lots_by_capital": max_lots_by_capital,
            }

    if max_lots_by_capital == 0:
        reason = "Insufficient balance for one options lot"

    elif max_lots_by_risk == 0:
        reason = "One options lot exceeds the planned risk budget"

    else:
        reason = (
            "One options lot exceeds the risk budget "
            "after estimated charges"
        )

    return {
        "status": "rejected",
        "reason": reason,
        "lots": 0,
        "quantity": 0,
        "max_lots_by_risk": max_lots_by_risk,
        "max_lots_by_capital": max_lots_by_capital,
        "risk_budget": risk_budget,
        "available_balance": available_balance,
    }
