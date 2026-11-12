FLAT_RATE = 4.99


def shipping_cost(items):
    return 0 if len(items) > 3 else FLAT_RATE


def shipping_label(name):
    return f"Ship to: {name}"
