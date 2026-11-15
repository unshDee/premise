CPU_THREADS = 8


def cpu_supported(num_bits):
    return num_bits in (4, 8)


def cpu_label(name):
    return f"CPU path: {name}"
