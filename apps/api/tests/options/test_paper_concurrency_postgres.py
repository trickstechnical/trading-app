
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from threading import Barrier

import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import Instrument, OptionContract, PaperAccount
from app.options.paper_execution import execute_options_paper_buy


TEST_DATABASE_URL = os.getenv("POSTGRES_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="POSTGRES_TEST_DATABASE_URL is not configured",
)


class PostgresTestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = TEST_DATABASE_URL
    START_PAPER_SCHEDULER = False


def test_concurrent_buys_cannot_overspend_account():
    app = create_app(PostgresTestConfig)

    with app.app_context():
        assert db.engine.dialect.name == "postgresql"

        # This test database must be dedicated to concurrency testing.
        assert PaperAccount.query.count() == 0

        account = PaperAccount(
            id=1,
            name="Concurrency Test Account",
            initial_balance=3000,
            balance=3000,
        )
        db.session.add(account)

        instrument = Instrument(
            symbol="NSE:SBIN-EQ",
            name="State Bank of India",
            exchange="NSE",
            instrument_type="EQUITY",
            tradable=True,
        )
        db.session.add(instrument)
        db.session.flush()

        contract = OptionContract(
            symbol="NSE:SBIN26DEC1130CE",
            underlying_instrument_id=instrument.id,
            exchange="NSE",
            expiry_date=date.today() + timedelta(days=30),
            strike_price=Decimal("1130"),
            option_type="CE",
            lot_size=25,
            tick_size=Decimal("0.05"),
            tradable=True,
        )
        db.session.add(contract)
        db.session.commit()

        contract_id = contract.id

    barrier = Barrier(2)

    def attempt_buy():
        with app.app_context():
            try:
                barrier.wait(timeout=10)

                return execute_options_paper_buy(
                    option_contract_id=contract_id,
                    lots=1,
                    price="100.00",
                    stop_loss="99.00",
                    target_price="102.00",
                    account_id=1,
                    risk_budget=Decimal("1000.00"),
                )
            except ValueError as exc:
                return {"status": "rejected", "reason": str(exc)}
            finally:
                db.session.remove()

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(attempt_buy),
                executor.submit(attempt_buy),
            ]
            results = [future.result(timeout=30) for future in futures]

        with app.app_context():
            account = db.session.get(PaperAccount, 1)

            from app.models import OptionsPaperOrder, OptionsPaperPosition

            orders = OptionsPaperOrder.query.filter_by(
                account_id=1,
                side="BUY",
            ).all()

            position = OptionsPaperPosition.query.filter_by(
                account_id=1,
                option_contract_id=contract_id,
            ).first()

            successful_buys = [
                result for result in results
                if result["status"] == "success"
            ]

            assert len(successful_buys) == 1
            assert len(orders) == 1
            assert position is not None
            assert position.quantity == 25
            assert account.balance >= 0

            print("Concurrent results:", results)
            print("Successful BUYs:", len(successful_buys))
            print("Final balance:", account.balance)
            print("Final position quantity:", position.quantity)

    finally:
        with app.app_context():
            db.session.rollback()
            db.session.execute(db.text("DELETE FROM options_paper_trades"))
            db.session.execute(db.text("DELETE FROM options_paper_orders"))
            db.session.execute(db.text("DELETE FROM options_paper_positions"))
            db.session.execute(db.text("DELETE FROM option_contracts"))
            db.session.execute(db.text("DELETE FROM instruments"))
            db.session.execute(db.text("DELETE FROM paper_accounts"))
            db.session.commit()
