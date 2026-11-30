from width_log import log_width


def warm_up(layers):
    return [log_width(x) for x in layers]
