
from decimal import Decimal

from app.models import (
    OptionsPaperOrder,
    OptionsPaperPosition,
    OptionsPaperTrade,
)


BUY_ENDPOINT = "/api/options/paper/buy"
SELL_ENDPOINT = "/api/options/paper/sell"


def test_complete_options_paper_buy_sell_lifecycle(
    app,
    paper_account,
    option_contract,
):
    with app.test_client() as client:
        initial_balance = Decimal(str(paper_account.balance))

        # --------------------------------------------------
        # 1. BUY one lot
        # --------------------------------------------------

        buy_response = client.post(
            BUY_ENDPOINT,
            json={
                "option_contract_id": option_contract.id,
                "lots": 1,
                "price": "28.80",
                "stop_loss": "27.80",
                "target_price": "30.80",
            },
        )

        assert buy_response.status_code == 200, buy_response.json

        # --------------------------------------------------
        # 2. Verify BUY transaction
        # --------------------------------------------------

        account = type(paper_account).query.get(paper_account.id)

        assert account.balance < initial_balance

        position = OptionsPaperPosition.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
        ).one()

        assert position.quantity == option_contract.lot_size
        assert position.average_price == Decimal("28.80")
        assert position.total_entry_value == Decimal("720.00")
        assert position.entry_charges > 0
        assert position.stop_loss == Decimal("27.80")
        assert position.target_price == Decimal("30.80")

        balance_after_buy = Decimal(str(account.balance))

        buy_order = OptionsPaperOrder.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
            side="BUY",
        ).one()

        assert buy_order.quantity == option_contract.lot_size
        assert buy_order.price == Decimal("28.80")
        assert buy_order.status == "FILLED"

        # --------------------------------------------------
        # 3. SELL the complete position
        # --------------------------------------------------

        sell_response = client.post(
            SELL_ENDPOINT,
            json={
                "option_contract_id": option_contract.id,
                "quantity": option_contract.lot_size,
                "price": "30.00",
                "exit_reason": "MANUAL",
            },
        )

        assert sell_response.status_code == 200, sell_response.json

        # --------------------------------------------------
        # 4. Verify SELL transaction
        # --------------------------------------------------

        account = type(paper_account).query.get(paper_account.id)

        assert Decimal(str(account.balance)) > balance_after_buy

        remaining_position = OptionsPaperPosition.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
        ).first()

        assert remaining_position is None

        sell_order = OptionsPaperOrder.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
            side="SELL",
        ).one()

        assert sell_order.quantity == option_contract.lot_size
        assert sell_order.price == Decimal("30.00")
        assert sell_order.status == "FILLED"

        # --------------------------------------------------
        # 5. Verify completed trade and realized P&L
        # --------------------------------------------------

        trade = OptionsPaperTrade.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
        ).one()

        assert trade.quantity == option_contract.lot_size
        assert trade.entry_price == Decimal("28.80")
        assert trade.exit_price == Decimal("30.00")

        expected_gross_pnl = (
            Decimal("30.00") - Decimal("28.80")
        ) * option_contract.lot_size

        assert trade.gross_pnl == expected_gross_pnl

        expected_net_pnl = (
            expected_gross_pnl
            - trade.entry_charges
            - trade.exit_charges
        )

        assert trade.net_pnl == expected_net_pnl
        assert trade.realized_pnl == expected_net_pnl
        assert trade.exit_reason == "MANUAL"

        # --------------------------------------------------
        # 6. Verify final balance reconciliation
        # --------------------------------------------------

        expected_final_balance = (
            initial_balance
            - buy_order.total_value
            - buy_order.charges
            + sell_order.total_value
            - sell_order.charges
        )

        assert Decimal(str(account.balance)) == expected_final_balance

        # --------------------------------------------------
        # 7. Verify complete order and trade history
        # --------------------------------------------------

        orders = OptionsPaperOrder.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
        ).all()

        trades = OptionsPaperTrade.query.filter_by(
            account_id=paper_account.id,
            option_contract_id=option_contract.id,
        ).all()

        assert len(orders) == 2
        assert len(trades) == 1
