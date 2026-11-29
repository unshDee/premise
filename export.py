from kernels import convert_weights, describe


def export_layer(layer):
    packed = convert_weights("marlin", layer["weights"], layer["scale"], input_dtype=None)
    return describe("marlin", layer["bits"]), packed
