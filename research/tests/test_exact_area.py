import numpy as np

from iccad2026_evaluate import check_overlap, check_dimension_hard_constraints
from solvers.trinity_adapter import input_instance, shelf_fallback
from solvers.trinity_joint import physical_metrics
from solvers.exact_area import polish_exact_area
from test_solver_contract import example


def test_exact_area_polishing_preserves_geometry_and_input_contract():
    inst = input_instance(*example())
    baseline = shelf_fallback(inst)
    original = baseline.copy()
    result, info = polish_exact_area(inst, baseline, iterations=2, policy="raw")
    np.testing.assert_array_equal(baseline, original)
    assert check_overlap([tuple(r) for r in result]) == 0
    assert check_dimension_hard_constraints(result, inst.target_positions, inst.constraints, 4) == 0
    np.testing.assert_allclose(np.prod(result[inst.is_soft, 2:], axis=1), inst.area_targets[inst.is_soft], rtol=1e-7)
    assert info["quality_ratio_bound"] <= 1 + 1e-9
    assert len(info["history"]) > 0


def test_exact_area_model_can_fix_a_blocked_boundary_constraint():
    empty = np.empty((0, 3))
    flags = np.zeros((2, 5))
    flags[0, 4] = 1
    inst = input_instance(2, [4., 4.], empty, empty, np.empty((0, 2)), flags, np.full((2, 4), -1.))
    baseline = np.array([[2., 0., 2., 2.], [0., 0., 2., 2.]])
    result, info = polish_exact_area(inst, baseline, iterations=2, policy="boundary")
    assert info["accepted"]
    assert physical_metrics(inst, result)[2] == 0
    assert check_overlap([tuple(r) for r in result]) == 0
    np.testing.assert_allclose(np.prod(result[:, 2:], axis=1), 4., rtol=1e-7)
