"""Packs quantized expert weights into the layout each kernel reads."""

GROUP_SIZE = 128


def convert_weights(backend, weights, scale, input_dtype, group_size=GROUP_SIZE):
    """Pack `weights` for `backend`. `input_dtype` selects the 8-bit activation path."""
    packed = [round(w / scale) for w in weights]
    if input_dtype == "int8":
        packed = repack_int8(packed)
    return {"backend": backend, "group_size": group_size, "weights": packed}


def repack_int8(values):
    """Shift signed values into the unsigned range the 8-bit path reads."""
    return [v + 128 for v in values]


def pack_factor(num_bits):
    """How many weights fit in one 32-bit word."""
    return 32 // num_bits


def describe(backend, num_bits):
    """Name of the path a layer is served by, for the load-time log."""
    return f"{backend}: W{num_bits}A16"
