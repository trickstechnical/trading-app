
from decimal import Decimal

import pytest

from app.models import (
    OptionsPaperOrder,
    OptionsPaperPosition,
)
from app.options import paper_execution


@pytest.fixture
def approved_sizing(monkeypatch):
    def mock_sizing(**kwargs):
        return {
            "status": "approved",
            "lots": 10,
        }

    monkeypatch.setattr(
        paper_execution,
        "calculate_option_position_size",
        mock_sizing,
    )


def test_successful_options_buy(
    app,
    db,
    paper_account,
    option_contract,
    approved_sizing,
):
    with app.app_context():
        result = paper_execution.execute_options_paper_buy(
            option_contract_id=option_contract.id,
            lots=1,
            price=Decimal("10.00"),
            stop_loss=Decimal("9.00"),
            target_price=Decimal("12.00"),
        )

        account = db.session.get(type(paper_account), paper_account.id)

        order = db.session.get(
            OptionsPaperOrder,
            result["order_id"],
        )
        position = db.session.get(
            OptionsPaperPosition,
            result["position_id"],
        )

        assert result["status"] == "success"
        assert order.side == "BUY"
        assert order.quantity == 25
        assert order.status == "FILLED"

        assert position.quantity == 25
        assert position.average_price == Decimal("10.00")
        assert position.stop_loss == Decimal("9.00")
        assert position.target_price == Decimal("12.00")

        assert account.balance < Decimal("100000.00")


def test_insufficient_balance_rejects_buy(
    app,
    db,
    paper_account,
    option_contract,
    approved_sizing,
):
    with app.app_context():
        paper_account.balance = Decimal("10.00")
        db.session.commit()

        with pytest.raises(ValueError, match="Insufficient"):
            paper_execution.execute_options_paper_buy(
                option_contract_id=option_contract.id,
                lots=1,
                price=Decimal("10.00"),
                stop_loss=Decimal("9.00"),
                target_price=Decimal("12.00"),
            )

        assert OptionsPaperOrder.query.count() == 0
        assert OptionsPaperPosition.query.count() == 0


def test_risk_budget_rejects_buy(
    app,
    db,
    paper_account,
    option_contract,
    approved_sizing,
):
    with app.app_context():
        with pytest.raises(ValueError, match="risk budget"):
            paper_execution.execute_options_paper_buy(
                option_contract_id=option_contract.id,
                lots=1,
                price=Decimal("100.00"),
                stop_loss=Decimal("50.00"),
                target_price=Decimal("200.00"),
            )

        assert OptionsPaperOrder.query.count() == 0
        assert OptionsPaperPosition.query.count() == 0


def test_expired_contract_rejects_buy(
    app,
    db,
    paper_account,
    option_contract,
    approved_sizing,
):
    with app.app_context():
        from datetime import date, timedelta

        option_contract.expiry_date = date.today() - timedelta(days=1)
        db.session.commit()

        with pytest.raises(ValueError, match="expired"):
            paper_execution.execute_options_paper_buy(
                option_contract_id=option_contract.id,
                lots=1,
                price=Decimal("10.00"),
                stop_loss=Decimal("9.00"),
                target_price=Decimal("12.00"),
            )

        assert OptionsPaperOrder.query.count() == 0


def test_non_tradable_contract_rejects_buy(
    app,
    db,
    paper_account,
    option_contract,
    approved_sizing,
):
    with app.app_context():
        option_contract.tradable = False
        db.session.commit()

        with pytest.raises(ValueError, match="not tradable"):
            paper_execution.execute_options_paper_buy(
                option_contract_id=option_contract.id,
                lots=1,
                price=Decimal("10.00"),
                stop_loss=Decimal("9.00"),
                target_price=Decimal("12.00"),
            )

        assert OptionsPaperOrder.query.count() == 0


def test_additional_buy_updates_existing_position(
    app,
    db,
    paper_account,
    option_contract,
    approved_sizing,
):
    with app.app_context():
        first = paper_execution.execute_options_paper_buy(
            option_contract_id=option_contract.id,
            lots=1,
            price=Decimal("10.00"),
            stop_loss=Decimal("9.00"),
            target_price=Decimal("12.00"),
        )

        second = paper_execution.execute_options_paper_buy(
            option_contract_id=option_contract.id,
            lots=1,
            price=Decimal("12.00"),
            stop_loss=Decimal("10.00"),
            target_price=Decimal("14.00"),
        )

        position = db.session.get(
            OptionsPaperPosition,
            first["position_id"],
        )

        assert first["position_id"] == second["position_id"]
        assert position.quantity == 50
        assert position.average_price == Decimal("11.00")
        assert position.stop_loss == Decimal("10.00")
        assert position.target_price == Decimal("14.00")

        assert OptionsPaperOrder.query.count() == 2
