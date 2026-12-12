import re


DEFAULT_CURRENCY = "INR"
SYMBOL_CURRENCIES = {"€": "EUR", "£": "GBP", "₹": "INR"}


def format_amount(value, currency, *, rupee_symbol=True):
    if value is None:
        return "—"
    if currency != DEFAULT_CURRENCY:
        prefix = "$" if currency == "$" else f"{currency} " if currency else ""
        return f"{prefix}{value:,.2f}"
    whole, decimal = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        higher = re.sub(r"(?<=\d)(?=(?:\d{2})+$)", ",", whole[:-3])
        whole = f"{higher},{whole[-3:]}"
    sign = "-" if value < 0 else ""
    prefix = "₹" if rupee_symbol else "INR "
    return f"{sign}{prefix}{whole}.{decimal}"
