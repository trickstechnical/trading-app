
from types import SimpleNamespace

import pytest

from app import create_app
from app.routes import options as options_routes


UNDERLYING_ID = 1
ENDPOINT = "/api/options/signals/generate"


class FakeInstrumentQuery:
    def __init__(self, instrument):
        self.instrument = instrument

    def get(self, instrument_id):
        if self.instrument and self.instrument.id == instrument_id:
            return self.instrument

        return None


@pytest.fixture
def client():
    app = create_app(start_paper_scheduler=False)
    app.config["TESTING"] = True

    with app.app_context():
        with app.test_client() as test_client:
            yield test_client


@pytest.fixture
def existing_instrument(monkeypatch):
    instrument = SimpleNamespace(
        id=UNDERLYING_ID,
        symbol="NSE:SBIN-EQ",
    )

    monkeypatch.setattr(
        options_routes.Instrument,
        "query",
        FakeInstrumentQuery(instrument),
    )

    return instrument


def test_missing_json_body_returns_400(client):
    response = client.post(ENDPOINT)

    assert response.status_code == 400
    assert response.json["error"] == "A JSON request body is required"


def test_missing_underlying_id_returns_400(client):
    response = client.post(
        ENDPOINT,
        json={"ml_threshold": 0.55},
    )

    assert response.status_code == 400
    assert response.json["error"] == "underlying_instrument_id is required"


@pytest.mark.parametrize(
    "underlying_id",
    ["invalid", 0, -1, True, 1.5],
)
def test_invalid_underlying_id_returns_400(client, underlying_id):
    response = client.post(
        ENDPOINT,
        json={"underlying_instrument_id": underlying_id},
    )

    assert response.status_code == 400
    assert response.json["error"] == (
        "underlying_instrument_id must be a positive integer"
    )


def test_missing_instrument_returns_404(client, monkeypatch):
    monkeypatch.setattr(
        options_routes.Instrument,
        "query",
        FakeInstrumentQuery(None),
    )

    response = client.post(
        ENDPOINT,
        json={"underlying_instrument_id": 999999},
    )

    assert response.status_code == 404
    assert response.json["error"] == "Underlying instrument not found"


@pytest.mark.parametrize(
    "threshold",
    [-0.1, 1.1, "invalid", True],
)
def test_invalid_ml_threshold_returns_400(
    client,
    existing_instrument,
    threshold,
):
    response = client.post(
        ENDPOINT,
        json={
            "underlying_instrument_id": UNDERLYING_ID,
            "ml_threshold": threshold,
        },
    )

    assert response.status_code == 400
    assert response.json["error"] == "ml_threshold must be between 0 and 1"


@pytest.mark.parametrize(
    "signal_result",
    [
        {
            "status": "signal_ready",
            "signal": {
                "direction": "BULLISH",
                "option_type": "CE",
            },
        },
        {
            "status": "no_signal",
            "stage": "trend",
            "reason": "Underlying trend is neutral",
        },
        {
            "status": "rejected",
            "stage": "market_data",
            "reason": "Option quote is stale",
        },
    ],
)
def test_signal_generator_response_is_returned(
    client,
    monkeypatch,
    existing_instrument,
    signal_result,
):
    captured = {}

    def fake_generate_signal(**kwargs):
        captured.update(kwargs)
        return signal_result

    monkeypatch.setattr(
        options_routes,
        "generate_option_signal",
        fake_generate_signal,
    )

    response = client.post(
        ENDPOINT,
        json={
            "underlying_instrument_id": UNDERLYING_ID,
            "ml_threshold": 0.60,
        },
    )

    assert response.status_code == 200
    assert response.json == signal_result

    assert captured["underlying_instrument_id"] == UNDERLYING_ID
    assert captured["ml_threshold"] == pytest.approx(0.60)


def test_default_ml_threshold_is_used(
    client,
    monkeypatch,
    existing_instrument,
):
    captured = {}

    def fake_generate_signal(**kwargs):
        captured.update(kwargs)
        return {"status": "no_signal"}

    monkeypatch.setattr(
        options_routes,
        "generate_option_signal",
        fake_generate_signal,
    )

    response = client.post(
        ENDPOINT,
        json={"underlying_instrument_id": UNDERLYING_ID},
    )

    assert response.status_code == 200
    assert captured["ml_threshold"] == pytest.approx(0.55)
