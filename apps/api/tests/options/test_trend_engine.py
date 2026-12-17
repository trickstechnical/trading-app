from app.options.trend_engine import calculate_trend_scores


def test_strong_bullish_trend_score():
    scores = calculate_trend_scores(
        {
            "ema_alignment": True,
            "price_above_fast_ema": True,
            "positive_momentum": True,
            "sufficient_ema_separation": True,
        },
        {
            "ema_alignment": False,
            "price_below_fast_ema": False,
            "negative_momentum": False,
            "sufficient_ema_separation": True,
        },
    )

    assert scores == {
        "bullish": 4,
        "bearish": 1,
        "maximum": 4,
    }


def test_mixed_trend_score():
    scores = calculate_trend_scores(
        {
            "ema_alignment": True,
            "price_above_fast_ema": False,
            "positive_momentum": False,
            "sufficient_ema_separation": True,
        },
        {
            "ema_alignment": False,
            "price_below_fast_ema": True,
            "negative_momentum": True,
            "sufficient_ema_separation": True,
        },
    )

    assert scores == {
        "bullish": 2,
        "bearish": 3,
        "maximum": 4,
    }


def test_weak_trend_score():
    scores = calculate_trend_scores(
        {
            "ema_alignment": False,
            "price_above_fast_ema": False,
            "positive_momentum": False,
            "sufficient_ema_separation": False,
        },
        {
            "ema_alignment": False,
            "price_below_fast_ema": False,
            "negative_momentum": False,
            "sufficient_ema_separation": False,
        },
    )

    assert scores == {
        "bullish": 0,
        "bearish": 0,
        "maximum": 4,
    }