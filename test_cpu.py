from kernels import convert_weights


def test_cpu_conversion_keeps_every_weight():
    layer = {"weights": [0.5, 1.0], "scale": 0.5}
    assert len(convert_weights("cpu", layer["weights"], layer["scale"], input_dtype="bf16")["weights"]) == 2
