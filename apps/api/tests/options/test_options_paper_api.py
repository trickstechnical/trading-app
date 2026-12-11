
import pytest
from decimal import Decimal

from app.models import (
    OptionsPaperOrder,
    OptionsPaperPosition,
    OptionsPaperTrade,
)
from app.routes import options as options_routes


BUY_ENDPOINT = "/api/options/paper/buy"
SELL_ENDPOINT = "/api/options/paper/sell"


@pytest.fixture
def client(app):
    with app.test_client() as test_client:
        yield test_client


# ------------------------------------------------------------------
# BUY endpoint
# ------------------------------------------------------------------


def test_buy_missing_json_returns_400(client):
    response = client.post(BUY_ENDPOINT)

    assert response.status_code == 400
    assert response.json["error"] == "A JSON request body is required"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"option_contract_id": 1},
        {
            "option_contract_id": 1,
            "lots": 1,
            "price": "28.80",
            "stop_loss": "27.80",
        },
    ],
)
def test_buy_missing_required_fields_returns_400(client, payload):
    response = client.post(BUY_ENDPOINT, json=payload)

    assert response.status_code == 400
    assert "fields" in response.json


def test_buy_calls_execution_service(
    client,
    monkeypatch,
    option_contract,
    paper_account,
):
    captured = {}

    expected_result = {
        "status": "success",
        "order_id": 101,
        "quantity": 25,
    }

    def fake_buy(**kwargs):
        captured.update(kwargs)
        return expected_result

    monkeypatch.setattr(
        options_routes,
        "execute_options_paper_buy",
        fake_buy,
    )

    response = client.post(
        BUY_ENDPOINT,
        json={
            "option_contract_id": option_contract.id,
            "lots": 1,
            "price": "28.80",
            "stop_loss": "27.80",
            "target_price": "30.80",
        },
    )

    assert response.status_code == 200
    assert response.json == expected_result

    assert captured["option_contract_id"] == option_contract.id
    assert captured["lots"] == 1
    assert captured["price"] == "28.80"
    assert captured["stop_loss"] == "27.80"
    assert captured["target_price"] == "30.80"
    assert captured["account_id"] == 1


def test_buy_value_error_returns_400(
    client,
    monkeypatch,
    option_contract,
):
    def fake_buy(**kwargs):
        raise ValueError("Insufficient paper account balance")

    monkeypatch.setattr(
        options_routes,
        "execute_options_paper_buy",
        fake_buy,
    )

    response = client.post(
        BUY_ENDPOINT,
        json={
            "option_contract_id": option_contract.id,
            "lots": 1,
            "price": "28.80",
            "stop_loss": "27.80",
            "target_price": "30.80",
        },
    )

    assert response.status_code == 400
    assert response.json["error"] == "Insufficient paper account balance"


# ------------------------------------------------------------------
# SELL endpoint
# ------------------------------------------------------------------


def test_sell_missing_json_returns_400(client):
    response = client.post(SELL_ENDPOINT)

    assert response.status_code == 400
    assert response.json["error"] == "A JSON request body is required"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"option_contract_id": 1},
        {"option_contract_id": 1, "quantity": 25},
    ],
)
def test_sell_missing_required_fields_returns_400(client, payload):
    response = client.post(SELL_ENDPOINT, json=payload)

    assert response.status_code == 400
    assert "fields" in response.json


def test_sell_calls_execution_service(
    client,
    monkeypatch,
    option_contract,
    paper_account,
):
    captured = {}

    expected_result = {
        "status": "success",
        "order_id": 102,
        "quantity": 25,
        "closed": True,
    }

    def fake_sell(**kwargs):
        captured.update(kwargs)
        return expected_result

    monkeypatch.setattr(
        options_routes,
        "execute_options_paper_sell",
        fake_sell,
    )

    response = client.post(
        SELL_ENDPOINT,
        json={
            "option_contract_id": option_contract.id,
            "quantity": 25,
            "price": "30.00",
            "exit_reason": "MANUAL",
        },
    )

    assert response.status_code == 200
    assert response.json == expected_result

    assert captured["option_contract_id"] == option_contract.id
    assert captured["quantity"] == 25
    assert captured["price"] == "30.00"
    assert captured["account_id"] == 1
    assert captured["exit_reason"] == "MANUAL"


def test_sell_uses_default_exit_reason(
    client,
    monkeypatch,
    option_contract,
):
    captured = {}

    def fake_sell(**kwargs):
        captured.update(kwargs)
        return {"status": "success"}

    monkeypatch.setattr(
        options_routes,
        "execute_options_paper_sell",
        fake_sell,
    )

    response = client.post(
        SELL_ENDPOINT,
        json={
            "option_contract_id": option_contract.id,
            "quantity": 25,
            "price": "30.00",
        },
    )

    assert response.status_code == 200
    assert captured["exit_reason"] == "MANUAL"


def test_sell_value_error_returns_400(
    client,
    monkeypatch,
    option_contract,
):
    def fake_sell(**kwargs):
        raise ValueError("No open options position found")

    monkeypatch.setattr(
        options_routes,
        "execute_options_paper_sell",
        fake_sell,
    )

    response = client.post(
        SELL_ENDPOINT,
        json={
            "option_contract_id": option_contract.id,
            "quantity": 25,
            "price": "30.00",
        },
    )

    assert response.status_code == 400
    assert response.json["error"] == "No open options position found"


# ------------------------------------------------------------------
# Account endpoint
# ------------------------------------------------------------------


def test_account_endpoint_returns_balance(client, paper_account):
    response = client.get("/api/options/paper/account")

    assert response.status_code == 200
    assert response.json["id"] == paper_account.id
    assert response.json["name"] == "Test Paper Account"
    assert response.json["initial_balance"] == "100000.00"
    assert response.json["balance"] == "100000.00"
    assert response.json["used_capital"] == "0.00"


def test_account_endpoint_returns_404_when_missing(client):
    response = client.get("/api/options/paper/account")

    assert response.status_code == 404
    assert response.json["error"] == "Paper account not found"


# ------------------------------------------------------------------
# Positions endpoint
# ------------------------------------------------------------------


def test_positions_endpoint_returns_empty_list(
    client,
    paper_account,
):
    response = client.get("/api/options/paper/positions")

    assert response.status_code == 200
    assert response.json["count"] == 0
    assert response.json["positions"] == []


def test_positions_endpoint_serializes_position(
    client,
    db,
    paper_account,
    option_contract,
):
    position = OptionsPaperPosition(
        account_id=paper_account.id,
        option_contract_id=option_contract.id,
        quantity=25,
        average_price=Decimal("28.80"),
        total_entry_value=Decimal("720.00"),
        entry_charges=Decimal("25.00"),
        stop_loss=Decimal("27.80"),
        target_price=Decimal("30.80"),
    )
    db.session.add(position)
    db.session.commit()

    response = client.get("/api/options/paper/positions")

    assert response.status_code == 200
    assert response.json["count"] == 1

    result = response.json["positions"][0]

    assert result["option_contract_id"] == option_contract.id
    assert result["symbol"] == option_contract.symbol
    assert result["quantity"] == 25
    assert result["average_price"] == "28.80"
    assert result["total_entry_value"] == "720.00"
    assert result["entry_charges"] == "25.00"
    assert result["stop_loss"] == "27.80"
    assert result["target_price"] == "30.80"


# ------------------------------------------------------------------
# Orders endpoint
# ------------------------------------------------------------------


def test_orders_endpoint_returns_empty_list(
    client,
    paper_account,
):
    response = client.get("/api/options/paper/orders")

    assert response.status_code == 200
    assert response.json["count"] == 0
    assert response.json["orders"] == []


def test_orders_endpoint_serializes_order(
    client,
    db,
    paper_account,
    option_contract,
):
    order = OptionsPaperOrder(
        account_id=paper_account.id,
        option_contract_id=option_contract.id,
        side="BUY",
        quantity=25,
        price=Decimal("28.80"),
        total_value=Decimal("720.00"),
        charges=Decimal("25.00"),
        status="FILLED",
        order_type="MARKET",
    )
    db.session.add(order)
    db.session.commit()

    response = client.get("/api/options/paper/orders")

    assert response.status_code == 200
    assert response.json["count"] == 1

    result = response.json["orders"][0]

    assert result["option_contract_id"] == option_contract.id
    assert result["symbol"] == option_contract.symbol
    assert result["side"] == "BUY"
    assert result["quantity"] == 25
    assert result["price"] == "28.80"
    assert result["total_value"] == "720.00"
    assert result["charges"] == "25.00"
    assert result["status"] == "FILLED"


# ------------------------------------------------------------------
# Trades endpoint
# ------------------------------------------------------------------


def test_trades_endpoint_returns_empty_list(
    client,
    paper_account,
):
    response = client.get("/api/options/paper/trades")

    assert response.status_code == 200
    assert response.json["count"] == 0
    assert response.json["total_realized_pnl"] == "0.00"
    assert response.json["trades"] == []


def test_trades_endpoint_serializes_trade(
    client,
    db,
    paper_account,
    option_contract,
):
    order = OptionsPaperOrder(
        account_id=paper_account.id,
        option_contract_id=option_contract.id,
        side="SELL",
        quantity=25,
        price=Decimal("30.00"),
        total_value=Decimal("750.00"),
        charges=Decimal("25.00"),
        status="FILLED",
        order_type="MARKET",
    )
    db.session.add(order)
    db.session.flush()

    trade = OptionsPaperTrade(
        account_id=paper_account.id,
        option_contract_id=option_contract.id,
        order_id=order.id,
        quantity=25,
        entry_price=Decimal("28.80"),
        exit_price=Decimal("30.00"),
        entry_charges=Decimal("25.00"),
        exit_charges=Decimal("25.00"),
        gross_pnl=Decimal("30.00"),
        net_pnl=Decimal("-20.00"),
        realized_pnl=Decimal("-20.00"),
        exit_reason="MANUAL",
    )
    db.session.add(trade)
    db.session.commit()

    response = client.get("/api/options/paper/trades")

    assert response.status_code == 200
    assert response.json["count"] == 1
    assert response.json["total_realized_pnl"] == "-20.00"

    result = response.json["trades"][0]

    assert result["option_contract_id"] == option_contract.id
    assert result["symbol"] == option_contract.symbol
    assert result["order_id"] == order.id
    assert result["quantity"] == 25
    assert result["entry_price"] == "28.80"
    assert result["exit_price"] == "30.00"
    assert result["gross_pnl"] == "30.00"
    assert result["net_pnl"] == "-20.00"
    assert result["realized_pnl"] == "-20.00"
    assert result["exit_reason"] == "MANUAL"
