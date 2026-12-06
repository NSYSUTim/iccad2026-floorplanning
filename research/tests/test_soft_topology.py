"""Constraint-guided orders must make genuine boundary/group contact possible."""
import numpy as np
import pytest

from iccad2026_evaluate import check_overlap
from solvers.trinity_adapter import input_instance
from solvers.trinity_joint import physical_metrics
from solvers.joint_socp import repair_joint


@pytest.mark.parametrize("kind", ["boundary", "groups"])
def test_constraint_guided_topology_fixes_blocked_soft_contact(kind, monkeypatch):
    monkeypatch.setenv("FLOORPLAN_TOPOLOGY_REPAIR", "1")
    if kind == "boundary":
        raw = np.array([[2., 0., 2., 2.], [0., 0., 2., 2.]])
        flags = np.zeros((2, 5))
        flags[0, 4] = 1
    else:
        raw = np.array([[0., 0., 2., 2.], [2., 0., 2., 2.], [4., 0., 2., 2.]])
        flags = np.zeros((3, 5))
        flags[[0, 2], 3] = 1
    n, empty = len(raw), np.empty((0, 3))
    inst = input_instance(n, np.full(n, 4.), empty, empty, np.empty((0, 2)), flags, np.full((n, 4), -1.))
    baseline, before = repair_joint(inst, raw, backend="native", policy="raw")
    improved, after = repair_joint(inst, raw, backend="native", policy=kind)
    assert baseline is not None, before
    assert improved is not None, after
    assert physical_metrics(inst, baseline)[2] == 1
    assert physical_metrics(inst, improved)[2] == 0
    assert check_overlap([tuple(r) for r in improved]) == 0
    np.testing.assert_allclose(np.prod(improved[:, 2:], axis=1), 4., rtol=1e-7)
