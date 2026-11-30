import os

import pytest
from fyers_apiv3 import fyersModel


@pytest.mark.integration
def test_fyers_connection():
    client_id = os.getenv("FYERS_CLIENT_ID")
    access_token = os.getenv("FYERS_ACCESS_TOKEN")

    assert client_id, "FYERS_CLIENT_ID is missing"
    assert access_token, "FYERS_ACCESS_TOKEN is missing"

    fyers = fyersModel.FyersModel(
        client_id=client_id,
        token=access_token,
        is_async=False,
        log_path="",
    )

    response = fyers.quotes({
        "symbols": "NSE:SBIN-EQ"
    })

    assert response.get("s") == "ok", response

    print("FYERS connection successful.")
    print(response)