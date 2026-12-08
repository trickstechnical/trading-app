from app.market_data.candle_builder import FiveMinuteCandleBuilder


def test_builds_five_minute_candle():
    completed = []

    builder = FiveMinuteCandleBuilder(on_candle=completed.append)

    # 09:15:05 UTC
    builder.process_message(
        {
            "type": "sf",
            "symbol": "NSE:SBIN-EQ",
            "ltp": 820,
            "vol_traded_today": 1000,
            "last_traded_time": 1795598105,
        }
    )

    # 09:16:10 UTC
    builder.process_message(
        {
            "type": "sf",
            "symbol": "NSE:SBIN-EQ",
            "ltp": 823,
            "vol_traded_today": 1010,
            "last_traded_time": 1795598170,
        }
    )

    # 09:18:20 UTC
    builder.process_message(
        {
            "type": "sf",
            "symbol": "NSE:SBIN-EQ",
            "ltp": 818,
            "vol_traded_today": 1025,
            "last_traded_time": 1795598300,
        }
    )

    # 09:20:02 UTC - triggers completion of the 09:15 candle.
    builder.process_message(
        {
            "type": "sf",
            "symbol": "NSE:SBIN-EQ",
            "ltp": 824,
            "vol_traded_today": 1030,
            "last_traded_time": 1795598402,
        }
    )

    assert len(completed) == 1

    candle = completed[0]

    assert candle.symbol == "NSE:SBIN-EQ"
    assert candle.open == 820
    assert candle.high == 823
    assert candle.low == 818
    assert candle.close == 818
    assert candle.volume == 25
