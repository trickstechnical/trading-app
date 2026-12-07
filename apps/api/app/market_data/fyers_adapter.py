
import os
import time as time_module
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from app.market_data.base import MarketDataAdapter


class NoHistoricalDataError(RuntimeError):
    """FYERS has no historical candles for the requested contract."""


class FyersAdapter(MarketDataAdapter):
    # Historical-data and market-data adapter only.
    # No order-placement methods are used.

    def __init__(
        self,
        client_id: str | None = None,
        access_token: str | None = None,
    ):
        self.client_id = client_id or os.getenv("FYERS_CLIENT_ID")
        token = access_token or os.getenv("FYERS_ACCESS_TOKEN")

        if not self.client_id or not token:
            raise RuntimeError(
                "Set FYERS_CLIENT_ID and FYERS_ACCESS_TOKEN."
            )

        try:
            from fyers_apiv3 import fyersModel
        except ImportError as exc:
            raise RuntimeError(
                "Install FYERS SDK: pip install fyers-apiv3"
            ) from exc

        self.client = fyersModel.FyersModel(
            client_id=self.client_id,
            token=token,
            is_async=False,
            log_path="",
        )
 
    def fetch_candles(
        self,
        symbol: str,
        start_date: date,
        end_date: date,
        resolution: str = "5",
    ) -> list[dict[str, Any]]:
        if end_date < start_date:
            raise ValueError(
                "end_date must be on or after start_date"
            )

        result = []
        chunk_start = start_date

        request_delay = 2.1
        max_rate_limit_retries = 3
        rate_limit_wait = 65

        while chunk_start <= end_date:
            chunk_end = min(
                chunk_start + timedelta(days=90),
                end_date,
            )

            start_dt = datetime.combine(
                chunk_start,
                time.min,
                tzinfo=timezone.utc,
            )

            end_dt = (
                datetime.combine(
                    chunk_end + timedelta(days=1),
                    time.min,
                    tzinfo=timezone.utc,
                )
                - timedelta(seconds=1)
            )

            payload = {
                "symbol": symbol,
                "resolution": resolution,
                "date_format": "0",
                "range_from": str(int(start_dt.timestamp())),
                "range_to": str(int(end_dt.timestamp())),
                "cont_flag": "1",
            }

            response = None

            for attempt in range(max_rate_limit_retries + 1):
                # Stay below the FYERS Standard plan limit.
                time_module.sleep(request_delay)

                response = self.client.history(data=payload)

                if (
                    isinstance(response, dict)
                    and response.get("s") == "ok"
                ):
                    break

                error_code = (
                    response.get("code")
                    if isinstance(response, dict)
                    else None
                )

                if str(error_code) == "-360":
                    if attempt >= max_rate_limit_retries:
                        raise RuntimeError(
                            f"FYERS rate limit persisted after "
                            f"{max_rate_limit_retries} retries for "
                            f"{symbol}. Full response: {response!r}"
                        )

                    logger.warning(
                        "FYERS history rate limit reached | "
                        "Symbol=%s | Retry=%s/%s | Waiting %s seconds",
                        symbol,
                        attempt + 1,
                        max_rate_limit_retries,
                        rate_limit_wait,
                    )

                    time_module.sleep(rate_limit_wait)
                    continue

                if (
                    isinstance(response, dict)
                    and response.get("s") == "no_data"
                ):
                    raise NoHistoricalDataError(
                        f"No historical candles available for {symbol}."
                    )

                raise RuntimeError(
                    f"FYERS history failed for {symbol}. "
                    f"Full response: {response!r}"
                )

            if (
                not isinstance(response, dict)
                or response.get("s") != "ok"
            ):
                raise RuntimeError(
                    f"FYERS history failed for {symbol}. "
                    f"Full response: {response!r}"
                )

            for row in response.get("candles", []):
                if isinstance(row, (list, tuple)) and len(row) >= 6:
                    result.append(
                        {
                            "timestamp": row[0],
                            "open": row[1],
                            "high": row[2],
                            "low": row[3],
                            "close": row[4],
                            "volume": row[5],
                        }
                    )

            chunk_start = chunk_end + timedelta(days=1)

        return result

    def fetch_option_chain(
        self,
        underlying_symbol: str,
        strike_count: int = 10,
        expiry_timestamp: str | None = None,
    ) -> dict[str, Any]:
        """
        Fetch option-chain data including OI and implied volatility.

        Args:
            underlying_symbol: Underlying symbol, e.g. NSE:SBIN-EQ.
            strike_count: Number of strikes on each side of ATM.
            expiry_timestamp: Optional expiry epoch timestamp.

        Returns:
            FYERS option-chain response dictionary.
        """

        if not underlying_symbol:
            raise ValueError(
                "underlying_symbol is required."
            )

        if not 1 <= strike_count <= 50:
            raise ValueError(
                "strike_count must be between 1 and 50."
            )

        payload = {
            "symbol": underlying_symbol,
            "strikecount": strike_count,
            "greeks": "1",
        }

        if expiry_timestamp:
            payload["timestamp"] = str(expiry_timestamp)

        # Keep requests spaced to reduce rate-limit risk.
        time_module.sleep(6.0)

        response = self.client.optionchain(data=payload)

        if not isinstance(response, dict):
            raise RuntimeError(
                "Invalid FYERS option-chain response: "
                f"{response!r}"
            )

        if response.get("s") != "ok":
            raise RuntimeError(
                f"FYERS option-chain failed for "
                f"{underlying_symbol}. Response: {response!r}"
            )

        data = response.get("data")

        if not isinstance(data, dict):
            raise RuntimeError(
                f"Missing option-chain data for "
                f"{underlying_symbol}. Response: {response!r}"
            )

        options_chain = data.get("optionsChain")

        if not isinstance(options_chain, list):
            raise RuntimeError(
                f"Invalid optionsChain for "
                f"{underlying_symbol}. Response: {response!r}"
            )

        return response
