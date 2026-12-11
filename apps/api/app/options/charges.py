
from decimal import Decimal, ROUND_HALF_UP


# FYERS standard NSE equity-options assumptions.
# Keep these configurable for future tariff changes.
BROKERAGE_PER_ORDER = Decimal("20.00")

NSE_TRANSACTION_RATE = Decimal("0.000355299")  # 0.0355299%
CLEARING_RATE = Decimal("0.00009")             # 0.009%
STT_RATE = Decimal("0.0015")                   # 0.15%, sell side
SEBI_RATE = Decimal("0.0000001")               # ₹10 per crore
NSE_IPFT_RATE = Decimal("0.0000005")            # ₹50 per crore
STAMP_DUTY_RATE = Decimal("0.00003")            # 0.003%, buy side
GST_RATE = Decimal("0.18")


def money(value: Decimal) -> Decimal:
    return value.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def calculate_options_charges(
    price: Decimal,
    quantity: int,
    side: str,
) -> dict[str, Decimal]:
    """
    Calculate estimated FYERS NSE equity-options charges.

    price:
        Option premium per unit.

    quantity:
        Number of option units, not number of lots.

    side:
        BUY or SELL.

    Brokerage is charged per executed order.
    """

    price = Decimal(str(price))
    side = side.upper()

    if side not in {"BUY", "SELL"}:
        raise ValueError("side must be BUY or SELL")

    if price <= 0:
        raise ValueError("price must be positive")

    if (
        isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or quantity <= 0
    ):
        raise ValueError("quantity must be a positive integer")

    turnover = price * quantity

    brokerage = BROKERAGE_PER_ORDER
    exchange_charges = turnover * NSE_TRANSACTION_RATE
    clearing_charges = turnover * CLEARING_RATE
    sebi_charges = turnover * SEBI_RATE
    ipft_charges = turnover * NSE_IPFT_RATE

    stt = (
        turnover * STT_RATE
        if side == "SELL"
        else Decimal("0")
    )

    stamp_duty = (
        turnover * STAMP_DUTY_RATE
        if side == "BUY"
        else Decimal("0")
    )

    gst = (
        brokerage
        + exchange_charges
        + clearing_charges
        + sebi_charges
        + ipft_charges
    ) * GST_RATE

    total_charges = (
        brokerage
        + exchange_charges
        + clearing_charges
        + sebi_charges
        + ipft_charges
        + stt
        + stamp_duty
        + gst
    )

    return {
        "turnover": money(turnover),
        "brokerage": money(brokerage),
        "exchange_charges": money(exchange_charges),
        "clearing_charges": money(clearing_charges),
        "sebi_charges": money(sebi_charges),
        "ipft_charges": money(ipft_charges),
        "stt": money(stt),
        "stamp_duty": money(stamp_duty),
        "gst": money(gst),
        "total_charges": money(total_charges),
    }
