
from decimal import Decimal

import pytest

from app.models import (
    OptionsPaperOrder,
    OptionsPaperPosition,
    OptionsPaperTrade,
)
from app.options.paper_execution import (
    execute_options_paper_buy,
    execute_options_paper_sell,
)


@pytest.fixture
def open_options_position(
    app,
    db,
    paper_account,
    option_contract,
    approved_sizing,
):
    with app.app_context():
        result = execute_options_paper_buy(
            option_contract_id=option_contract.id,
            lots=1,
            price=Decimal("10.00"),
            stop_loss=Decimal("9.00"),
            target_price=Decimal("12.00"),
        )

        return result


@pytest.fixture
def approved_sizing(monkeypatch):
    def mock_sizing(**kwargs):
        return {
            "status": "approved",
            "lots": 10,
        }

    monkeypatch.setattr(
        "app.options.paper_execution.calculate_option_position_size",
        mock_sizing,
    )


def test_profitable_full_exit(
    app,
    db,
    paper_account,
    option_contract,
    open_options_position,
):
    with app.app_context():
        result = execute_options_paper_sell(
            option_contract_id=option_contract.id,
            quantity=25,
            price=Decimal("12.00"),
            exit_reason="TARGET",
        )

        assert result["status"] == "success"
        assert result["position_closed"] is True
        assert result["remaining_quantity"] == 0
        assert Decimal(result["gross_pnl"]) == Decimal("50.00")
        assert Decimal(result["net_pnl"]) > Decimal("0.00")

        assert OptionsPaperPosition.query.count() == 0
        assert OptionsPaperTrade.query.count() == 1
        assert OptionsPaperOrder.query.filter_by(side="SELL").count() == 1


def test_loss_making_full_exit(
    app,
    db,
    paper_account,
    option_contract,
    open_options_position,
):
    with app.app_context():
        result = execute_options_paper_sell(
            option_contract_id=option_contract.id,
            quantity=25,
            price=Decimal("8.00"),
            exit_reason="STOP_LOSS",
        )

        assert result["status"] == "success"
        assert result["position_closed"] is True
        assert Decimal(result["gross_pnl"]) == Decimal("-50.00")
        assert Decimal(result["net_pnl"]) < Decimal("-50.00")

        assert OptionsPaperPosition.query.count() == 0
        assert OptionsPaperTrade.query.count() == 1


def test_partial_exit_preserves_remaining_position(
    app,
    db,
    paper_account,
    option_contract,
    open_options_position,
):
    with app.app_context():
        result = execute_options_paper_sell(
            option_contract_id=option_contract.id,
            quantity=10,
            price=Decimal("12.00"),
        )

        position = OptionsPaperPosition.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
        ).one()

        assert result["position_closed"] is False
        assert result["remaining_quantity"] == 15
        assert position.quantity == 15
        assert position.total_entry_value == Decimal("150.00")

        assert OptionsPaperTrade.query.count() == 1


def test_partial_exit_allocates_entry_charges(
    app,
    db,
    paper_account,
    option_contract,
    open_options_position,
):
    with app.app_context():
        position = OptionsPaperPosition.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
        ).one()

        original_charges = Decimal(str(position.entry_charges))

        result = execute_options_paper_sell(
            option_contract_id=option_contract.id,
            quantity=10,
            price=Decimal("12.00"),
        )

        trade = OptionsPaperTrade.query.one()
        remaining_position = OptionsPaperPosition.query.one()

        assert Decimal(str(trade.entry_charges)) == (
            original_charges * Decimal("10") / Decimal("25")
        ).quantize(Decimal("0.01"))

        assert (
            Decimal(str(trade.entry_charges))
            + Decimal(str(remaining_position.entry_charges))
            == original_charges
        )


def test_rejects_quantity_above_open_position(
    app,
    db,
    paper_account,
    option_contract,
    open_options_position,
):
    with app.app_context():
        with pytest.raises(ValueError, match="only 25 units"):
            execute_options_paper_sell(
                option_contract_id=option_contract.id,
                quantity=50,
                price=Decimal("12.00"),
            )

        assert OptionsPaperTrade.query.count() == 0
        assert OptionsPaperOrder.query.filter_by(side="SELL").count() == 0
        assert OptionsPaperPosition.query.one().quantity == 25


def test_rejects_sell_without_open_position(
    app,
    db,
    paper_account,
    option_contract,
):
    with app.app_context():
        with pytest.raises(ValueError, match="No open options position"):
            execute_options_paper_sell(
                option_contract_id=option_contract.id,
                quantity=25,
                price=Decimal("12.00"),
            )

        assert OptionsPaperTrade.query.count() == 0
        assert OptionsPaperOrder.query.count() == 0


def test_full_exit_preserves_trade_history(
    app,
    db,
    paper_account,
    option_contract,
    open_options_position,
):
    with app.app_context():
        execute_options_paper_sell(
            option_contract_id=option_contract.id,
            quantity=25,
            price=Decimal("12.00"),
        )

        trade = OptionsPaperTrade.query.one()

        assert trade.quantity == 25
        assert trade.entry_price == Decimal("10.00")
        assert trade.exit_price == Decimal("12.00")
        assert trade.exit_reason == "MANUAL"
        assert trade.realized_pnl == trade.net_pnl
