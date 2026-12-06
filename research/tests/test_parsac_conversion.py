import numpy as np
from solvers.parsac_adapter import decode_engine_positions


def test_native_xywh_schema_does_not_swap_positions_and_sizes():
    native = [[100, 200, 300, 400, 5], [0, 10, 20, 30, 0]]
    np.testing.assert_allclose(decode_engine_positions(native, 100),
                               [[1, 2, 3, 4], [0, 0.1, 0.2, 0.3]])
