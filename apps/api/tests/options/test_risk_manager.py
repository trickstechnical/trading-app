
from decimal import Decimal

import pytest

from app.options.risk_manager import calculate_option_position_size


def test_calculates_approved_whole_lot_position():
    result = calculate_option_position_size(
        entry_price=Decimal("100"),
        stop_loss=Decimal("99"),
        lot_size=750,
        available_balance=Decimal("100000"),
    )

    assert result["status"] == "approved"
    assert result["lots"] > 0
    assert result["quantity"] % 750 == 0
    assert result["planned_loss"] <= Decimal("1000")
    assert result["required_capital"] <= Decimal("100000")

def test_rejects_when_one_lot_exceeds_risk_budget():
    result = calculate_option_position_size(
        entry_price=Decimal("100"),
        stop_loss=Decimal("90"),
        lot_size=750,
        available_balance=Decimal("100000"),
        risk_budget=Decimal("100"),
    )

    assert result["status"] == "rejected"
    assert result["lots"] == 0


def test_rejects_when_one_lot_exceeds_available_balance():
    result = calculate_option_position_size(
        entry_price=Decimal("100"),
        stop_loss=Decimal("90"),
        lot_size=750,
        available_balance=Decimal("100"),
    )

    assert result["status"] == "rejected"
    assert result["lots"] == 0


def test_charges_are_included_in_planned_loss():
    result = calculate_option_position_size(
        entry_price=Decimal("100"),
        stop_loss=Decimal("99"),
        lot_size=750,
        available_balance=Decimal("100000"),
    )

    assert result["status"] == "approved"
    assert result["planned_loss"] == (
        result["price_risk"]
        + result["entry_charges"]
        + result["estimated_exit_charges"]
    )


@pytest.mark.parametrize(
    ("entry", "stop", "lot_size", "balance", "risk"),
    [
        ("0", "90", 750, "100000", "1000"),
        ("100", "100", 750, "100000", "1000"),
        ("100", "110", 750, "100000", "1000"),
        ("100", "90", 0, "100000", "1000"),
        ("100", "90", 750, "-1", "1000"),
        ("100", "90", 750, "100000", "0"),
    ],
)
def test_invalid_risk_inputs(entry, stop, lot_size, balance, risk):
    with pytest.raises(ValueError):
        calculate_option_position_size(
            entry_price=Decimal(entry),
            stop_loss=Decimal(stop),
            lot_size=lot_size,
            available_balance=Decimal(balance),
            risk_budget=Decimal(risk),
        )
