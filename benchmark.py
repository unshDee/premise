from kernels import convert_weights


def benchmark(layers):
    return [convert_weights("marlin", x["weights"], x["scale"]) for x in layers]
