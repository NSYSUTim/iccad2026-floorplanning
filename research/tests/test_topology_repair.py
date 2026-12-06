import numpy as np

from iccad2026_evaluate import check_overlap, check_dimension_hard_constraints
from solvers.trinity_adapter import input_instance
from solvers.joint_socp import prepare_problem, repair_joint
from solvers.topology_repair import find_path_conflict, repair_relations


def chain_input():
    empty = np.empty((0, 3))
    flags = np.zeros((3, 5))
    flags[2, 1] = 1
    targets = np.array([[-1., -1., -1., -1.], [-1., -1., -1., -1.], [5., 0., 2., 2.]])
    instance = input_instance(3, [36., 36., 4.], empty, empty, np.empty((0, 2)), flags, targets)
    raw = np.array([[-3., 0., 6., 6.], [0., 0., 6., 6.], [5., 0., 2., 2.]])
    return instance, raw


def test_path_repair_resolves_global_capacity_conflict_and_returns_legal_layout(monkeypatch):
    monkeypatch.setenv("FLOORPLAN_TOPOLOGY_REPAIR", "0")
    instance, raw = chain_input()
    boxes, rel, _, _ = prepare_problem(instance, raw)
    conflict = find_path_conflict(instance, boxes, rel)
    assert conflict["kind"] == "path_exceeds_anchor"
    assert conflict["minimum_position"] == 6 and conflict["anchor_position"] == 5
    corrected, info = repair_relations(instance, boxes, rel, seconds=1.)
    assert info["status"] == "repaired"
    assert find_path_conflict(instance, boxes, corrected) is None
    monkeypatch.setenv("FLOORPLAN_TOPOLOGY_REPAIR", "1")
    result, info = repair_joint(instance, raw, backend="native")
    assert result is not None, info
    assert check_overlap([tuple(r) for r in result]) == 0
    assert check_dimension_hard_constraints(result, instance.target_positions, instance.constraints, 3) == 0
    np.testing.assert_allclose(np.prod(result[:2, 2:], axis=1), [36., 36.], rtol=1e-7)


def test_positive_cycle_is_a_hard_topology_contradiction():
    instance, boxes = chain_input()
    rel = {(0, 1): (0, 0, 1), (1, 2): (0, 1, 2), (0, 2): (0, 2, 0)}
    conflict = find_path_conflict(instance, boxes, rel)
    assert conflict["kind"] == "positive_cycle"
    assert conflict["nodes"][0] == conflict["nodes"][-1]
