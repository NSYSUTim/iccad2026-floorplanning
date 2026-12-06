import numpy as np
import pytest

from solvers.trinity_adapter import input_instance, _valid
from solvers.wire_compaction import compact_wirelength
from solvers.trinity_joint import physical_metrics


@pytest.mark.parametrize("ordered,expected", [(False, [7., 8.]), (True, [6., 7.])])
def test_compaction_moves_connected_group_toward_pins_with_anchors_and_frame_preserved(ordered, expected):
    raw = np.array([[0., 0., 1., 1.], [3., 0., 1., 1.],
                    [4., 0., 1., 1.], [10., 0., 1., 1.]])
    flags = np.array([[1, 1, 0, 0, 9], [1, 0, 1, 1, 0],
                      [1, 0, 1, 1, 0], [1, 1, 0, 0, 10]])
    target = raw.copy()
    target[1:3, :2] = -1.
    inst = input_instance(4, np.ones(4), np.empty((0, 3)),
                          np.array([[0, 1, 2.], [1, 2, 2.]]),
                          np.array([[7.5, .5], [8.5, .5]]), flags, target)
    result, info = compact_wirelength(inst, raw, ordered=ordered)
    assert info["accepted"], info
    assert _valid(inst, result)
    np.testing.assert_array_equal(result[[0, 3]], raw[[0, 3]])
    np.testing.assert_array_equal(result[:, 2:], raw[:, 2:])
    np.testing.assert_allclose(result[1:3, 0], expected, atol=1e-6)
    old, new = physical_metrics(inst, raw), physical_metrics(inst, result)
    assert new[0] < old[0]
    assert new[1] <= old[1]
    assert new[2] == old[2] == 0.


def test_all_preplaced_geometry_cannot_be_changed_to_follow_a_pin():
    raw = np.array([[0., 0., 2., 2.], [2., 0., 2., 2.]])
    flags = np.array([[1, 1, 0, 1, 9], [1, 1, 0, 1, 10]])
    inst = input_instance(2, np.array([4., 4.]), np.empty((0, 3)),
                          np.array([[0, 1, 1.]]), np.array([[100., 1.]]), flags, raw)
    result, info = compact_wirelength(inst, raw)
    np.testing.assert_array_equal(result, raw)
    assert not info["accepted"]
