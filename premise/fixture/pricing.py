"""Pricing helpers shared by the rest of the shop."""

CURRENCY = "EUR"


def total(items, tax_rate):
    """Sum of item prices with tax applied."""
    subtotal = sum(price for _, price in items)
    return round(subtotal * (1 + tax_rate), 2)


def subtotal(items):
    """Sum of item prices before tax."""
    return sum(price for _, price in items)


def cheapest(items):
    """Lowest priced item, or None for an empty list."""
    return min(items, key=lambda item: item[1], default=None)


def format_money(amount):
    """Render an amount for display."""
    return f"{amount:.2f} {CURRENCY}"
