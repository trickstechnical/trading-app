
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app import create_app
from app.options import signal_generator

IST = ZoneInfo("Asia/Kolkata")
TEST_NOW = datetime(2026, 12, 11, 10, 0, tzinfo=IST)

UNDERLYING_ID = 1
CONTRACT_ID = 58811


class FakeCandleQuery:
    def filter_by(self, **kwargs):
        return self

    def order_by(self, *args):
        return self

    def first(self):
        return SimpleNamespace(
            timestamp=TEST_NOW,
            close=1125.90,
        )


class FakeCandle:
    query = FakeCandleQuery()
    timestamp = SimpleNamespace(desc=lambda: None)


class FakeAccountQuery:
    def __init__(self, account):
        self.account = account

    def filter_by(self, **kwargs):
        return self

    def first(self):
        return self.account


@pytest.fixture
def app_context():
    app = create_app(start_paper_scheduler=False)

    with app.app_context():
        yield app


@pytest.fixture
def setup_signal_generator(monkeypatch, app_context):
    monkeypatch.setattr(signal_generator, "Candle", FakeCandle)
    monkeypatch.setattr(
        signal_generator,
        "is_market_open",
        lambda now: True,
    )
    monkeypatch.setattr(
        signal_generator,
        "is_candle_fresh",
        lambda timestamp, now: True,
    )

    account = SimpleNamespace(
        id=1,
        name="Default Paper Account",
        balance=Decimal("100000.00"),
    )

    monkeypatch.setattr(
        signal_generator.PaperAccount,
        "query",
        FakeAccountQuery(account),
    )

    def configure(
        direction="BULLISH",
        market_valid=True,
        ml_probability=0.70,
        available_balance=Decimal("100000.00"),
        atr=1.00,
    ):
        account.balance = Decimal(str(available_balance))

        option_type = "CE" if direction == "BULLISH" else "PE"

        trend = {
            "status": "analyzed",
            "direction": direction,
            "option_type": option_type,
        }

        selection = {
            "status": "selected",
            "contract_id": CONTRACT_ID,
            "contract_symbol": "NSE:SBIN26DEC1130CE",
            "expiry": "2026-12-29",
            "strike": 1130,
            "lot_size": 750,
            "tick_size": 0.05,
        }

        market_data = {
            "is_valid": market_valid,
            "quote": {
                "ltp": 28.65,
                "bid": 28.60,
                "ask": 28.80,
                "spread_pct": 0.70,
            },
        }

        ml_result = {
            "probability": ml_probability,
            "threshold": 0.55,
            "passes_threshold": ml_probability >= 0.55,
            "timestamp": TEST_NOW,
            "features": {
                "atr_14": atr,
            },
        }

        monkeypatch.setattr(
            signal_generator,
            "analyze_underlying_trend",
            lambda instrument_id: trend,
        )
        monkeypatch.setattr(
            signal_generator,
            "select_atm_option_contract",
            lambda **kwargs: selection,
        )
        monkeypatch.setattr(
            signal_generator,
            "validate_option_market_data",
            lambda **kwargs: market_data,
        )
        monkeypatch.setattr(
            signal_generator,
            "score_option_contract",
            lambda **kwargs: ml_result,
        )

        return trend, selection, market_data, ml_result

    return configure


@pytest.mark.parametrize(
    ("direction", "expected_option_type"),
    [
        ("BULLISH", "CE"),
        ("BEARISH", "PE"),
    ],
)
def test_direction_selects_correct_option(
    setup_signal_generator,
    direction,
    expected_option_type,
):
    setup_signal_generator(direction=direction)

    result = signal_generator.generate_option_signal(
        UNDERLYING_ID,
        now=TEST_NOW,
    )

    assert result["status"] == "signal_ready"
    assert result["signal"]["direction"] == direction
    assert result["signal"]["option_type"] == expected_option_type


def test_low_ml_probability_returns_no_signal(setup_signal_generator):
    setup_signal_generator(ml_probability=0.40)

    result = signal_generator.generate_option_signal(
        UNDERLYING_ID,
        now=TEST_NOW,
    )

    assert result["status"] == "no_signal"
    assert result["stage"] == "ml"


def test_invalid_market_data_rejects_signal(setup_signal_generator):
    setup_signal_generator(market_valid=False)

    result = signal_generator.generate_option_signal(
        UNDERLYING_ID,
        now=TEST_NOW,
    )

    assert result["status"] == "rejected"
    assert result["stage"] == "market_data"


def test_valid_data_returns_signal_ready(setup_signal_generator):
    setup_signal_generator(
        direction="BULLISH",
        market_valid=True,
        ml_probability=0.70,
        atr=1.00,
    )

    result = signal_generator.generate_option_signal(
        UNDERLYING_ID,
        now=TEST_NOW,
    )

    assert result["status"] == "signal_ready"

    signal = result["signal"]

    assert signal["entry_price"] == 28.80
    assert signal["stop_loss"] == pytest.approx(27.80)
    assert signal["target"] == pytest.approx(30.80)
    assert signal["risk_per_unit"] == pytest.approx(1.00)
    assert signal["reward_per_unit"] == pytest.approx(2.00)

    assert signal["lots"] > 0
    assert signal["quantity"] == signal["lots"] * 750
    assert signal["planned_loss"] <= 1000
    assert signal["required_capital"] <= 100000


def test_insufficient_balance_returns_no_signal(setup_signal_generator):
    setup_signal_generator(
        available_balance=Decimal("100.00"),
    )

    result = signal_generator.generate_option_signal(
        UNDERLYING_ID,
        now=TEST_NOW,
    )

    assert result["status"] == "no_signal"
    assert result["stage"] == "position_sizing"
    assert result["position_size"]["lots"] == 0


def test_stale_underlying_candle_is_rejected(
    setup_signal_generator,
    monkeypatch,
):
    setup_signal_generator()

    monkeypatch.setattr(
        signal_generator,
        "is_candle_fresh",
        lambda timestamp, now: False,
    )

    result = signal_generator.generate_option_signal(
        UNDERLYING_ID,
        now=TEST_NOW,
    )

    assert result["status"] == "rejected"
    assert result["stage"] == "market_data"
    assert result["reason"] == "Underlying candle is stale"
