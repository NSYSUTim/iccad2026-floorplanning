"""Weighted-pin objective and an independent conic formulation check."""
import numpy as np
import pytest

from solvers.trinity_adapter import input_instance
from solvers.native_socp import solve_native
from solvers.joint_socp import solve_cvxpy


def test_wire_term_moves_a_fixed_shape_to_its_terminal_without_moving_anchor():
    inst = input_instance(2, np.ones(2), np.array([[0, 1, .2]]),
                          np.array([[0, 1, 2.]]), np.array([[10., .5]]),
                          np.array([[1, 1, 0, 0, 0], [1, 0, 0, 0, 0]]),
                          np.array([[0., 0., 1., 1.], [-1., -1., 1., 1.]]))
    raw = np.array([[0., 0., 1., 1.], [2., 0., 1., 1.]])
    rel = {(0, 1): (0, 0, 1)}
    control, _ = solve_native(inst, raw, rel, [], wire_weight=0.)
    native, info = solve_native(inst, raw, rel, [], wire_weight=30.)
    reference, ref_info = solve_cvxpy(inst, raw, rel, [], wire_weight=30.)
    assert native is not None and reference is not None
    np.testing.assert_allclose(native[0], raw[0], atol=1e-6)
    assert native[1, 0] == pytest.approx(9.5, abs=1e-5)
    assert abs(native[1, 0] + .5 - 10.) < abs(control[1, 0] + .5 - 10.)
    np.testing.assert_allclose(native[:, 2:], np.ones((2, 2)), atol=1e-6)
    assert info["objective"] == pytest.approx(ref_info["objective"], rel=2e-6)


def test_zero_weight_retains_the_original_conic_solution():
    inst = input_instance(2, np.array([4., 4.]), np.array([[0, 1, 3.]]),
                          np.empty((0, 3)), np.empty((0, 2)), np.zeros((2, 5)))
    raw = np.array([[0., 0., 2., 2.], [3., 0., 2., 2.]])
    rel = {(0, 1): (0, 0, 1)}
    a, ia = solve_native(inst, raw, rel, [])
    b, ib = solve_native(inst, raw, rel, [], wire_weight=0.)
    np.testing.assert_array_equal(a, b)
    assert ia["objective"] == ib["objective"]
