from kernels import convert_weights, describe


def log_width(layer):
    packed = convert_weights("cpu", layer["weights"], layer["scale"], input_dtype="bf16")
    return describe("cpu", layer["bits"]), len(packed["weights"])
