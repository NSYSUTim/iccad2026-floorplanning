import numpy as np
import pytest
from iccad2026_evaluate import check_overlap, check_dimension_hard_constraints
from solvers.trinity_adapter import input_instance, shelf_fallback
from solvers.trinity_joint import physical_metrics, dominates
from solvers.joint_socp import repair_joint
from solvers.joint_socp import prepare_problem
from test_solver_contract import example


def test_pareto_acceptance_rejects_quality_tradeoffs():
    assert dominates((9.0, 9.0, 0), (10.0, 10.0, 0))
    assert not dominates((11.0, 8.0, 0), (10.0, 10.0, 0))
    assert not dominates((8.0, 8.0, 0.1), (10.0, 10.0, 0))


@pytest.mark.parametrize("backend", ["cvxpy", "native"])
def test_joint_shape_repair_keeps_anchors_and_exact_soft_areas(backend):
    args = example()
    inst = input_instance(*args)
    prediction = shelf_fallback(inst)
    prediction[2, :2] = [-0.1, 2.0]
    result, info = repair_joint(inst, prediction, seconds=2.0, backend=backend)
    assert result is not None, info
    assert check_overlap([tuple(x) for x in result]) == 0
    assert check_dimension_hard_constraints(result, inst.target_positions, args[5], 4) == 0
    np.testing.assert_allclose(np.prod(result[inst.is_soft, 2:], axis=1), inst.area_targets[inst.is_soft], rtol=1e-7)
    assert np.min(result[:, :2]) >= -1e-9
    assert len(physical_metrics(inst, result)) == 3


def test_fixed_block_does_not_use_soft_shape_trust_to_fit_before_anchor():
    empty = np.empty((0, 3))
    flags = np.array([[1, 0, 0, 0, 0], [0, 1, 0, 0, 0]])
    target = np.array([[-1., -1., 4., 2.], [3., 0., 2., 2.]])
    inst = input_instance(2, [8., 4.], empty, empty, np.empty((0, 2)), flags, target)
    raw = np.array([[-1., 0., 4., 2.], [3., 0., 2., 2.]])
    _, rel, _, _ = prepare_problem(inst, raw)
    assert rel[(0, 1)] != (0, 0, 1)  # x>=0 and fixed width 4 cannot fit before x=3
    result, info = repair_joint(inst, raw, backend="native")
    assert result is not None, info
    assert check_overlap([tuple(r) for r in result]) == 0
    np.testing.assert_array_equal(result[1], target[1])
    np.testing.assert_array_equal(result[0, 2:], target[0, 2:])
