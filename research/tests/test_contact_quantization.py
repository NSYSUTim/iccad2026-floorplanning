import numpy as np

from solvers.contact_quantization import canonicalize_contacts
from solvers.trinity_adapter import input_instance
from solvers.trinity_joint import physical_metrics
from trinity.floorplan.geometry import overlapping_pairs


def instance():
    flags = np.zeros((3, 5))
    flags[:, 3] = 1
    flags[0, 1] = 1
    target = np.full((3, 4), -1.)
    target[0] = (0., 0., 2., 2.)
    return input_instance(3, np.full(3, 4.), np.empty((0, 3)), np.empty((0, 3)),
                          np.empty((0, 2)), flags, target)


def test_closes_numeric_chain_without_overlap_or_anchor_change():
    inst = instance()
    before = np.array([[0., 0., 2., 2.], [2.+1e-8, 0., 2., 2.], [4.+2e-8, 0., 2., 2.]])
    untouched = before.copy()
    after, info = canonicalize_contacts(inst, before)
    assert physical_metrics(inst, before)[2] > 0
    assert physical_metrics(inst, after)[2] == 0
    assert not overlapping_pairs(after, eps=0.)
    assert np.array_equal(before, untouched)
    assert np.array_equal(after[0], before[0])
    assert any(h['accepted'] for h in info['history'])


def test_never_accepts_rounding_that_creates_any_positive_overlap():
    inst = instance()
    inst.target_positions[0, 2] = 2.+1e-8
    before = np.array([[0., 0., 2.+1e-8, 2.], [2.+1e-8, 0., 2., 2.], [4.+1e-8, 0., 2., 2.]])
    after, info = canonicalize_contacts(inst, before)
    assert any(h['strict_overlap'] and not h['accepted'] for h in info['history'])
    assert np.array_equal(after, before)


def test_preserves_already_exact_solution():
    before = np.array([[0., 0., 2., 2.], [2., 0., 2., 2.], [4., 0., 2., 2.]])
    after, _ = canonicalize_contacts(instance(), before)
    assert np.array_equal(before, after)
