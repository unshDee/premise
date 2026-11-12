from pricing import format_money, total


def invoice_line(items):
    return "Total due: " + format_money(total(items, 0.2))
