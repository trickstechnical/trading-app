
from decimal import Decimal

import pytest

from app.options.charges import calculate_options_charges


def test_options_buy_charges():
    result = calculate_options_charges(
        price=Decimal("100"),
        quantity=750,
        side="BUY",
    )

    assert result["turnover"] == Decimal("75000.00")
    assert result["brokerage"] == Decimal("20.00")
    assert result["stt"] == Decimal("0.00")
    assert result["stamp_duty"] == Decimal("2.25")
    assert result["total_charges"] > Decimal("20.00")


def test_options_sell_charges():
    result = calculate_options_charges(
        price=Decimal("110"),
        quantity=750,
        side="SELL",
    )

    assert result["turnover"] == Decimal("82500.00")
    assert result["brokerage"] == Decimal("20.00")
    assert result["stt"] == Decimal("123.75")
    assert result["stamp_duty"] == Decimal("0.00")
    assert result["total_charges"] > result["stt"]


@pytest.mark.parametrize(
    ("price", "quantity", "side"),
    [
        (Decimal("0"), 750, "BUY"),
        (Decimal("-1"), 750, "BUY"),
        (Decimal("100"), 0, "BUY"),
        (Decimal("100"), -1, "SELL"),
        (Decimal("100"), True, "BUY"),
        (Decimal("100"), 750, "INVALID"),
    ],
)
def test_invalid_options_charge_inputs(price, quantity, side):
    with pytest.raises(ValueError):
        calculate_options_charges(price, quantity, side)
