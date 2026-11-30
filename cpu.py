from kernels import convert_weights

CPU_THREADS = 8


def serve_on_cpu(layer):
    return convert_weights("cpu", layer["weights"], layer["scale"], input_dtype="bf16")


def cpu_supported(num_bits):
    return num_bits in (4, 8)


def cpu_label(name):
    return f"CPU: {name}"
