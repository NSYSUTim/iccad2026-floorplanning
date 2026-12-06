import numpy as np
import pytest

from solvers.contact_snap import snap_contacts_preserving_anchors
from solvers.trinity_adapter import input_instance, _valid


@pytest.mark.parametrize("pinned_index", [0, 1])
def test_contact_roundoff_is_closed_without_moving_either_anchor(pinned_index):
    boxes = np.array([[2., 1., 2., 2.], [4. + 1e-10, 1., 2., 2.]])
    if pinned_index == 1:
        boxes[1, 0] = 4.
        boxes[0, 0] -= 1e-10
    flags = np.zeros((2, 5))
    flags[:, 3] = 1
    flags[pinned_index, 1] = 1
    target = np.full((2, 4), -1.)
    target[pinned_index] = boxes[pinned_index]
    empty = np.empty((0, 3))
    inst = input_instance(2, [4., 4.], empty, empty, np.empty((0, 2)), flags, target)
    original = boxes.copy()
    snapped = snap_contacts_preserving_anchors(inst, boxes, [(0, 0, 1)])
    np.testing.assert_array_equal(snapped[pinned_index], boxes[pinned_index])
    np.testing.assert_array_equal(snapped[:, 2:], boxes[:, 2:])
    assert snapped[0, 0] + snapped[0, 2] == snapped[1, 0]
    assert _valid(inst, snapped)
    np.testing.assert_array_equal(boxes, original)
    large_gap = boxes.copy()
    free_index = 1 - pinned_index
    large_gap[free_index, 0] += 1e-3 if free_index == 1 else -1e-3
    np.testing.assert_array_equal(snap_contacts_preserving_anchors(inst, large_gap, [(0, 0, 1)]), large_gap)
