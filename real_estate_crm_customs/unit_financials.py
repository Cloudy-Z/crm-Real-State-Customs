"""Pure, rounded financial calculations for Real Estate Unit records."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

RATE = Decimal("0.025")
ZERO = Decimal("0")


class UnitFinancialError(ValueError):
    """A supplied financial input cannot be used safely."""


def _decimal(value, label):
    if value in (None, ""):
        return ZERO
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise UnitFinancialError(f"{label} must be a valid number.") from exc
    if not result.is_finite():
        raise UnitFinancialError(f"{label} must be a finite number.")
    if result < ZERO:
        raise UnitFinancialError(f"{label} cannot be negative.")
    return result


def _round(value, precision):
    try:
        digits = int(precision)
        if digits != precision or not 0 <= digits <= 6:
            raise ValueError
        return value.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError, OverflowError) as exc:
        raise UnitFinancialError("Amount or currency precision is out of range.") from exc


def _checked(value, label):
    if value in (None, "", False, 0, "0"):
        return False
    if value in (True, 1, "1"):
        return True
    raise UnitFinancialError(f"{label} must be checked or unchecked.")


def calculate_unit_financials(
    paid=None, over_price=None, remaining=None, over_is_gross=False, precision=2,
    *, over_type=None, maintenance_included=False, paid_maintenance=None,
    remaining_maintenance=None,
):
    """Calculate actual selling price without inventing an asking price.

    Original (total_at_contract) = Paid + Remaining.
    Gross Over = Net Over + 2.5% of Paid + 2.5% of Total Price Net.
    Down = Paid + Gross Over + included already-paid maintenance.
    Actual selling = Down + Remaining. Remaining maintenance is never added.

    The historical gross-over reverse conversion is unchanged. ``over_type``
    takes precedence when supplied; old clients can still use over_is_gross.
    Blank sale inputs produce blank sale totals, not a free asking price.
    """
    if over_type not in (None, "", "Net", "Gross"):
        raise UnitFinancialError("Over Type must be Net or Gross.")
    gross = over_type == "Gross" if over_type else _checked(over_is_gross, "Over Is Gross")
    included = _checked(maintenance_included, "Maintenance Included")
    inputs = ((paid, "Paid"), (over_price, "Over Price"), (remaining, "Remaining"),
              (paid_maintenance, "Paid Maintenance"), (remaining_maintenance, "Remaining Maintenance"))
    amounts = [_round(_decimal(value, label), precision) for value, label in inputs]
    paid_display, over_display, remaining_display, paid_maint, remaining_maint = amounts
    sale_supplied = any(value not in (None, "") for value in (paid, over_price, remaining))
    result = {
        "paid": paid_display if paid not in (None, "") else None,
        "over_price": over_display if over_price not in (None, "") else None,
        "remaining": remaining_display if remaining not in (None, "") else None,
        "paid_maintenance": paid_maint if paid_maintenance not in (None, "") else None,
        "remaining_maintenance": remaining_maint if remaining_maintenance not in (None, "") else None,
        "total_maintenance": paid_maint + remaining_maint if any(
            value not in (None, "") for value in (paid_maintenance, remaining_maintenance)
        ) else None,
    }
    if not sale_supplied:
        result.update(dict.fromkeys(("over_net", "over_gross", "down_payment", "property_tax",
                                    "commission", "total_price_net", "total_at_contract",
                                    "total_selling_price", "total_gross")))
        return result

    # Retain the 2.5% conversion and component-first ROUND_HALF_UP policy.
    if gross:
        over_net = (over_display - Decimal("0.050") * paid_display - RATE * remaining_display) / Decimal("1.025")
        if over_net < ZERO:
            raise UnitFinancialError("Gross Over Price is too small to cover the calculated tax and commission.")
    else:
        over_net = over_display
    over_net = _round(over_net, precision)
    property_tax = _round(paid_display * RATE, precision)
    total_price_net = paid_display + over_net + remaining_display
    commission = _round(total_price_net * RATE, precision)
    if gross:
        # The entered gross amount is authoritative. Independent rounding of
        # reverse-net, tax and commission can differ by a cent. Assign that
        # rounding residual to commission so every visible component reconciles.
        commission = over_display - over_net - property_tax
    over_gross = over_net + property_tax + commission
    down = paid_display + over_gross + (paid_maint if included else ZERO)
    actual = down + remaining_display
    result.update({
        "over_net": over_net, "over_gross": over_gross, "down_payment": down,
        "property_tax": property_tax, "commission": commission,
        "total_price_net": total_price_net, "total_at_contract": paid_display + remaining_display,
        "total_selling_price": actual, "total_gross": actual,
    })
    return result
