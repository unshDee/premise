from kernels import convert_weights


def benchmark(layers):
    return [convert_weights("marlin", x["weights"], x["scale"], input_dtype=None) for x in layers]
