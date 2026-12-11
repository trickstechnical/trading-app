
from datetime import datetime
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from app import db
from app.models import (
    OptionContract,
    OptionsPaperOrder,
    OptionsPaperPosition,
    OptionsPaperTrade,
    PaperAccount,
)
from app.options.charges import calculate_options_charges, money
from app.options.signal_generator import calculate_option_position_size


INDIA_TZ = ZoneInfo("Asia/Kolkata")
DEFAULT_ACCOUNT_ID = 1
DEFAULT_RISK_BUDGET = Decimal("1000.00")


def _decimal(value, field_name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{field_name} must be a valid number")

    if not result.is_finite():
        raise ValueError(f"{field_name} must be a finite number")

    return result


def execute_options_paper_buy(
    option_contract_id: int,
    lots: int,
    price,
    stop_loss,
    target_price,
    account_id: int = DEFAULT_ACCOUNT_ID,
    risk_budget: Decimal = DEFAULT_RISK_BUDGET,
) -> dict:
    """Execute a paper BUY. No broker or live-order API is called."""

    if (
        isinstance(option_contract_id, bool)
        or not isinstance(option_contract_id, int)
        or option_contract_id <= 0
    ):
        raise ValueError("option_contract_id must be a positive integer")

    if isinstance(lots, bool) or not isinstance(lots, int) or lots <= 0:
        raise ValueError("lots must be a positive integer")

    entry_price = _decimal(price, "price")
    requested_stop = _decimal(stop_loss, "stop_loss")
    requested_target = _decimal(target_price, "target_price")
    risk_budget = _decimal(risk_budget, "risk_budget")

    if entry_price <= 0:
        raise ValueError("price must be positive")

    if requested_stop <= 0 or requested_stop >= entry_price:
        raise ValueError("stop_loss must be positive and below entry price")

    if requested_target <= entry_price:
        raise ValueError("target_price must be above entry price")

    if risk_budget <= 0:
        raise ValueError("risk_budget must be positive")

    try:
        account = (
            PaperAccount.query
            .filter_by(id=account_id)
            .with_for_update()
            .first()
        )

        if account is None:
            raise ValueError("Paper account not found")

        contract = db.session.get(OptionContract, option_contract_id)

        if contract is None:
            raise ValueError("Option contract not found")

        if not contract.tradable:
            raise ValueError("Option contract is not tradable")

        today = datetime.now(INDIA_TZ).date()

        if contract.expiry_date < today:
            raise ValueError("Cannot buy an expired option contract")

        lot_size = contract.lot_size

        if (
            isinstance(lot_size, bool)
            or not isinstance(lot_size, int)
            or lot_size <= 0
        ):
            raise ValueError("Option contract has an invalid lot size")

        tick_size = _decimal(contract.tick_size, "tick_size")

        if tick_size <= 0:
            raise ValueError("Option contract has an invalid tick size")

        if entry_price % tick_size != 0:
            raise ValueError(
                f"Entry price must be a multiple of tick size {tick_size}"
            )

        quantity = lots * lot_size
        order_value = money(entry_price * quantity)

        buy_charges = calculate_options_charges(
            price=entry_price,
            quantity=quantity,
            side="BUY",
        )
        total_buy_charges = buy_charges["total_charges"]
        required_capital = money(order_value + total_buy_charges)

        sizing = calculate_option_position_size(
            entry_price=entry_price,
            stop_loss=requested_stop,
            lot_size=lot_size,
            available_balance=Decimal(str(account.balance)),
            risk_budget=risk_budget,
        )

        if sizing["status"] != "approved":
            raise ValueError(sizing.get("reason", "Position sizing rejected"))

        if lots > sizing["lots"]:
            raise ValueError(
                f"Requested {lots} lots, but risk and capital limits "
                f"allow at most {sizing['lots']} lots"
            )

        if Decimal(str(account.balance)) < required_capital:
            raise ValueError("Insufficient paper account balance")

        position = (
            OptionsPaperPosition.query
            .filter_by(
                account_id=account.id,
                option_contract_id=contract.id,
            )
            .with_for_update()
            .first()
        )

        if position is None:
            total_quantity = quantity
            total_entry_value = order_value
            total_entry_charges = total_buy_charges
            average_price = money(total_entry_value / total_quantity)
            effective_stop = requested_stop
            effective_target = requested_target

        else:
            total_quantity = position.quantity + quantity
            total_entry_value = money(
                Decimal(str(position.total_entry_value)) + order_value
            )
            total_entry_charges = money(
                Decimal(str(position.entry_charges)) + total_buy_charges
            )
            average_price = money(total_entry_value / total_quantity)

            previous_stop = (
                Decimal(str(position.stop_loss))
                if position.stop_loss is not None
                else requested_stop
            )
            effective_stop = max(previous_stop, requested_stop)

            previous_target = (
                Decimal(str(position.target_price))
                if position.target_price is not None
                else requested_target
            )
            effective_target = max(previous_target, requested_target)

        if effective_stop >= average_price:
            raise ValueError(
                "The combined position stop-loss must be below its average price"
            )

        if effective_target <= average_price:
            raise ValueError(
                "The combined position target must be above its average price"
            )

        estimated_exit_charges = calculate_options_charges(
            price=effective_stop,
            quantity=total_quantity,
            side="SELL",
        )["total_charges"]

        combined_planned_loss = money(
            (average_price - effective_stop) * total_quantity
            + total_entry_charges
            + estimated_exit_charges
        )

        if combined_planned_loss > risk_budget:
            raise ValueError(
                "Combined position would exceed the risk budget "
                f"({combined_planned_loss} > {risk_budget})"
            )

        order = OptionsPaperOrder(
            account_id=account.id,
            option_contract_id=contract.id,
            side="BUY",
            quantity=quantity,
            price=entry_price,
            total_value=order_value,
            charges=total_buy_charges,
            status="FILLED",
            order_type="MARKET",
        )
        db.session.add(order)

        if position is None:
            position = OptionsPaperPosition(
                account_id=account.id,
                option_contract_id=contract.id,
                quantity=total_quantity,
                average_price=average_price,
                total_entry_value=total_entry_value,
                entry_charges=total_entry_charges,
                stop_loss=effective_stop,
                target_price=effective_target,
                updated_at=datetime.now(INDIA_TZ),
            )
            db.session.add(position)
        else:
            position.quantity = total_quantity
            position.average_price = average_price
            position.total_entry_value = total_entry_value
            position.entry_charges = total_entry_charges
            position.stop_loss = effective_stop
            position.target_price = effective_target
            position.updated_at = datetime.now(INDIA_TZ)

        account.balance = money(
            Decimal(str(account.balance)) - required_capital
        )

        db.session.commit()

        return {
            "status": "success",
            "message": "Options paper BUY executed",
            "order_id": order.id,
            "position_id": position.id,
            "contract_id": contract.id,
            "symbol": contract.symbol,
            "side": "BUY",
            "lots": lots,
            "lot_size": lot_size,
            "quantity": quantity,
            "price": str(entry_price),
            "order_value": str(order_value),
            "buy_charges": str(total_buy_charges),
            "required_capital": str(required_capital),
            "average_price": str(average_price),
            "position_quantity": total_quantity,
            "stop_loss": str(effective_stop),
            "target_price": str(effective_target),
            "planned_loss": str(combined_planned_loss),
            "remaining_balance": str(account.balance),
        }

    except Exception:
        db.session.rollback()
        raise


def execute_options_paper_sell(
    option_contract_id: int,
    quantity: int,
    price,
    account_id: int = DEFAULT_ACCOUNT_ID,
    exit_reason: str = "MANUAL",
) -> dict:
    """
    Execute a paper SELL for an existing options position.

    Quantity is option units, not lots.
    Supports partial and full position exits.
    """

    if (
        isinstance(option_contract_id, bool)
        or not isinstance(option_contract_id, int)
        or option_contract_id <= 0
    ):
        raise ValueError("option_contract_id must be a positive integer")

    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise ValueError("quantity must be a positive integer")

    exit_price = _decimal(price, "price")

    if exit_price <= 0:
        raise ValueError("price must be positive")

    if not isinstance(exit_reason, str) or not exit_reason.strip():
        raise ValueError("exit_reason must be a non-empty string")

    exit_reason = exit_reason.strip().upper()

    if len(exit_reason) > 30:
        raise ValueError("exit_reason cannot exceed 30 characters")

    try:
        # Serialize all account balance changes with the same account lock
        # used by BUY and the existing equity paper-trading service.
        account = (
            PaperAccount.query
            .filter_by(id=account_id)
            .with_for_update()
            .first()
        )

        if account is None:
            raise ValueError("Paper account not found")

        contract = db.session.get(OptionContract, option_contract_id)

        if contract is None:
            raise ValueError("Option contract not found")

        tick_size = _decimal(contract.tick_size, "tick_size")

        if tick_size <= 0:
            raise ValueError("Option contract has an invalid tick size")

        if exit_price % tick_size != 0:
            raise ValueError(
                f"Exit price must be a multiple of tick size {tick_size}"
            )

        position = (
            OptionsPaperPosition.query
            .filter_by(
                account_id=account.id,
                option_contract_id=contract.id,
            )
            .with_for_update()
            .first()
        )

        if position is None:
            raise ValueError("No open options position found")

        if quantity > position.quantity:
            raise ValueError(
                f"Cannot sell {quantity} units; "
                f"only {position.quantity} units are open"
            )

        previous_quantity = position.quantity
        average_price = Decimal(str(position.average_price))
        previous_entry_value = Decimal(str(position.total_entry_value))
        previous_entry_charges = Decimal(str(position.entry_charges))

        is_full_exit = quantity == previous_quantity

        # Allocate the remaining entry value and charges proportionally.
        # The final exit receives the exact remaining amounts to avoid
        # accumulated rounding differences.
        if is_full_exit:
            allocated_entry_value = previous_entry_value
            allocated_entry_charges = previous_entry_charges
        else:
            allocated_entry_value = money(
                previous_entry_value * quantity / previous_quantity
            )
            allocated_entry_charges = money(
                previous_entry_charges * quantity / previous_quantity
            )

        exit_value = money(exit_price * quantity)

        sell_charges = calculate_options_charges(
            price=exit_price,
            quantity=quantity,
            side="SELL",
        )
        total_exit_charges = sell_charges["total_charges"]

        gross_pnl = money(
            (exit_price - average_price) * quantity
        )

        net_pnl = money(
            gross_pnl
            - allocated_entry_charges
            - total_exit_charges
        )

        net_proceeds = money(exit_value - total_exit_charges)

        order = OptionsPaperOrder(
            account_id=account.id,
            option_contract_id=contract.id,
            side="SELL",
            quantity=quantity,
            price=exit_price,
            total_value=exit_value,
            charges=total_exit_charges,
            status="FILLED",
            order_type="MARKET",
        )
        db.session.add(order)
        db.session.flush()

        trade = OptionsPaperTrade(
            account_id=account.id,
            option_contract_id=contract.id,
            order_id=order.id,
            quantity=quantity,
            entry_price=average_price,
            exit_price=exit_price,
            entry_charges=allocated_entry_charges,
            exit_charges=total_exit_charges,
            gross_pnl=gross_pnl,
            net_pnl=net_pnl,
            realized_pnl=net_pnl,
            exit_reason=exit_reason,
        )
        db.session.add(trade)

        # Credit the account with the exit proceeds after SELL charges.
        account.balance = money(
            Decimal(str(account.balance)) + net_proceeds
        )

        remaining_quantity = previous_quantity - quantity

        if is_full_exit:
            db.session.delete(position)
        else:
            position.quantity = remaining_quantity
            position.total_entry_value = money(
                previous_entry_value - allocated_entry_value
            )
            position.entry_charges = money(
                previous_entry_charges - allocated_entry_charges
            )
            position.updated_at = datetime.now(INDIA_TZ)

        db.session.commit()

        return {
            "status": "success",
            "message": "Options paper SELL executed",
            "order_id": order.id,
            "trade_id": trade.id,
            "position_id": position.id,
            "contract_id": contract.id,
            "symbol": contract.symbol,
            "side": "SELL",
            "quantity": quantity,
            "price": str(exit_price),
            "exit_value": str(exit_value),
            "entry_price": str(average_price),
            "entry_charges": str(allocated_entry_charges),
            "exit_charges": str(total_exit_charges),
            "gross_pnl": str(gross_pnl),
            "net_pnl": str(net_pnl),
            "realized_pnl": str(net_pnl),
            "exit_reason": exit_reason,
            "remaining_quantity": remaining_quantity,
            "position_closed": is_full_exit,
            "remaining_balance": str(account.balance),
        }

    except Exception:
        db.session.rollback()
        raise
