import numpy as np

from solvers.trinity_adapter import input_instance, nonnegative_repack, _valid


def test_origin_conflict_repair_keeps_soft_shape_and_immutable_anchor():
    inst = input_instance(2, np.array([1., 2.]), np.empty((0, 3)), np.empty((0, 3)),
                          np.empty((0, 2)), np.array([[1, 1, 0, 0, 0], [0, 0, 0, 0, 0]]),
                          np.array([[0., 0., 1., 1.], [-1., -1., -1., -1.]]))
    raw = np.array([[0., 0., 1., 1.], [-2., 0., 2., 1.]])
    result = nonnegative_repack(inst, raw, repair_topology=True)
    assert _valid(inst, result)
    np.testing.assert_array_equal(result[0], raw[0])
    np.testing.assert_array_equal(result[:, 2:], raw[:, 2:])
