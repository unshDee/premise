from kernels import convert_weights


def load_layer(layer):
    return convert_weights("marlin", layer["weights"], layer["scale"], input_dtype=None)
