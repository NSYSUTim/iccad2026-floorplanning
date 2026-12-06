"""Meaningful checks: masked reference geometry, immutable inputs, hard legality."""
import numpy as np
import pytest
import torch

from iccad2026_evaluate import check_area_tolerance, check_dimension_hard_constraints, check_overlap
from solvers.trinity_adapter import (TrinityPriorOptimizer, _check_input_only,
                                     input_instance, search_objective, shelf_fallback, wire_lower_bound,
                                     repair_anchor_relations)
from trinity.floorplan.scoring.cost import hpwl_fast
from trinity.floorplan.legalize.scale_pack import scale_pack_legalize
from trinity.floorplan.types import Placement


def example():
    area = torch.tensor([4., 6., 4., 9.])
    flags = torch.tensor([[0, 1, 0, 0, 0], [1, 0, 0, 0, 0],
                          [0, 0, 1, 0, 0], [0, 0, 0, 0, 0]])
    # Unknown entries are intentionally poisoned to check the adapter masks them.
    target = torch.tensor([[0., 0., 2., 2.], [999., 999., 2., 3.],
                           [999., 999., 999., 999.], [999., 999., 999., 999.]])
    b2b = torch.tensor([[0., 1., 2.], [1., 2., 1.], [-1., -1., -1.]])
    p2b = torch.tensor([[0., 0., 1.], [1., 3., 1.]])
    pins = torch.tensor([[0., 0.], [6., 6.]])
    return (4, area, b2b, p2b, pins, flags, target)


def test_masks_free_and_fixed_position_geometry_without_mutating_inputs():
    args = example()
    original = args[-1].clone()
    inst = input_instance(*args)
    np.testing.assert_array_equal(inst.target_positions[2:], -np.ones((2, 4)))
    np.testing.assert_array_equal(inst.target_positions[1], [-1, -1, 2, 3])
    assert inst.gt_positions is inst.metrics is inst.test_id is None
    assert torch.equal(args[-1], original)


def test_shelf_keeps_immutable_geometry_and_passes_official_hard_checks():
    args = example()
    inst = input_instance(*args)
    boxes = shelf_fallback(inst)
    positions = [tuple(x) for x in boxes]
    assert check_overlap(positions) == 0
    assert check_area_tolerance(positions, args[1], skip_indices={0, 1}) == 0
    assert check_dimension_hard_constraints(positions, inst.target_positions, args[5], 4) == 0
    assert np.min(boxes[:, :2]) >= 0


def test_rejects_reference_metrics_even_if_accidentally_attached():
    inst = input_instance(*example())
    inst.metrics = np.zeros(8)
    with pytest.raises(ValueError, match="reference"):
        _check_input_only(inst)
    with pytest.raises(ValueError, match="reference"):
        search_objective(inst, np.zeros((4, 4)))


def test_real_solve_interface_and_official_legality(monkeypatch):
    monkeypatch.setenv("FLOORPLAN_REFINE_STEPS", "3")
    monkeypatch.setenv("FLOORPLAN_SAMPLES", "1")
    args = example()
    before = [x.clone() for x in args[1:]]
    result = TrinityPriorOptimizer().solve(*args)
    assert isinstance(result, list) and len(result) == 4
    assert check_overlap(result) == 0
    assert check_area_tolerance(result, args[1], skip_indices={0, 1}) == 0
    assert check_dimension_hard_constraints(result, input_instance(*args).target_positions, args[5], 4) == 0
    assert all(torch.equal(x, saved) for x, saved in zip(args[1:], before))


def test_negative_prediction_is_repaired_without_moving_preplaced_anchor():
    inst = input_instance(*example())
    prediction = shelf_fallback(inst)
    prediction[2, :2] = [-1.9, 0.0]
    repaired = scale_pack_legalize(Placement(prediction, inst), reshape=False).xywh
    assert np.min(repaired[:, :2]) >= -1e-9
    np.testing.assert_array_equal(repaired[0], inst.target_positions[0])
    assert check_overlap([tuple(x) for x in repaired]) == 0


def test_input_relaxation_is_a_wirelength_lower_bound():
    inst = input_instance(*example())
    bound = wire_lower_bound(inst)
    assert 0 < bound <= hpwl_fast(Placement(shelf_fallback(inst), inst)) + 1e-6


def test_anchor_relation_does_not_require_space_left_of_origin():
    inst = input_instance(*example())
    boxes = shelf_fallback(inst)
    boxes[2, :2] = [-1.5, 0]
    repaired = repair_anchor_relations(inst, boxes, {(0, 2): (0, 2, 0)})
    axis, lo, hi = repaired[(0, 2)]
    assert (axis, lo, hi) != (0, 2, 0)
    if hi == 0:
        assert boxes[0, axis] >= boxes[2, axis + 2]
