
from decimal import Decimal, ROUND_HALF_UP, DecimalException, InvalidOperation


TWO_PLACES = Decimal("0.01")


def to_decimal(value, field_name):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"{field_name} must be a valid number")

    if not result.is_finite():
        raise ValueError(f"{field_name} must be finite")

    return result


def money(value):
    try:
        return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except DecimalException:
        raise ValueError(
            "Amount exceeds supported calculation precision"
        ) from None


def calculate_sale_price(
    quantity,
    purchase_price,
    gst_rate=18,
    markup_rate=25
):
    """
    Calculate purchase cost, GST and selling price.

    markup_rate means profit percentage on purchase cost,
    not gross profit margin on selling price.

    All input prices are in INR (rupees).
    """

    quantity = to_decimal(quantity, "Quantity")
    purchase_price = to_decimal(purchase_price, "Purchase price")
    gst_rate = to_decimal(gst_rate, "GST rate")
    markup_rate = to_decimal(markup_rate, "Markup rate")

    if quantity <= 0:
        raise ValueError("Quantity must be greater than zero")

    if purchase_price < 0:
        raise ValueError("Purchase price cannot be negative")

    if not Decimal("0") <= gst_rate <= Decimal("100"):
        raise ValueError("GST rate must be between 0 and 100")

    if markup_rate < 0:
        raise ValueError("Markup rate cannot be negative")

    try:
        # Purchase calculation
        purchase_subtotal = money(quantity * purchase_price)
        input_gst = money(purchase_subtotal * gst_rate / 100)
        purchase_total = money(purchase_subtotal + input_gst)

        # Selling calculation
        selling_price_per_unit = money(
            purchase_price * (1 + markup_rate / 100)
        )

        selling_subtotal = money(quantity * selling_price_per_unit)
        output_gst = money(selling_subtotal * gst_rate / 100)
        selling_total = money(selling_subtotal + output_gst)

        # Profit before GST
        gross_profit = money(selling_subtotal - purchase_subtotal)

        # Display-only unit price including GST
        selling_price_including_gst = money(
            selling_price_per_unit * (1 + gst_rate / 100)
        )

    except DecimalException:
        raise ValueError(
            "Input values exceed supported calculation precision"
        ) from None

    return {
        "quantity": str(quantity),
        "purchase_price_per_unit": str(money(purchase_price)),
        "purchase_subtotal": str(purchase_subtotal),
        "input_gst": str(input_gst),
        "purchase_total_including_gst": str(purchase_total),
        "markup_rate_percent": str(markup_rate),
        "selling_price_per_unit_excluding_gst": str(selling_price_per_unit),
        "selling_price_per_unit_including_gst_display": str(
            selling_price_including_gst
        ),
        "selling_subtotal": str(selling_subtotal),
        "output_gst": str(output_gst),
        "selling_total_including_gst": str(selling_total),
        "gross_profit_before_gst": str(gross_profit)
    }