from pricing import total


def daily_report(orders):
    return [total(items, 0.2) for items in orders]
