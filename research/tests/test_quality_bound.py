import itertools

import pytest
from iccad2026_evaluate import compute_cost
from solvers.quality_bound import uncapped_quality_ratio_bound, certified_quality_improvement


@pytest.mark.parametrize("baseline,candidate", [
    ((100., 200., .25), (110., 220., .10)),
    ((0., 100., .25), (0., 110., .10)),
    ((10., 10., 0.), (9., 9., 0.)),
])
def test_quality_certificate_agrees_with_official_formula_for_unknown_references(baseline, candidate):
    assert certified_quality_improvement(candidate, baseline)
    for wire_ref, area_ref in itertools.product((0., 1e-9, .1, 10., 100., 1000.), repeat=2):
        def actual(metrics):
            wire, area, violation = metrics
            return compute_cost((wire - wire_ref) / max(wire_ref, 1e-6),
                                (area - area_ref) / max(area_ref, 1e-6), violation, 1., True)
        assert actual(candidate) <= actual(baseline) + 1e-9


def test_insufficient_violation_reduction_is_not_certified():
    assert not certified_quality_improvement((130., 260., .20), (100., 200., .25))
    assert not certified_quality_improvement((5., 5., .1), (10., 10., 0.))
    assert not certified_quality_improvement((1., 100., 0.), (0., 100., .2))
    assert uncapped_quality_ratio_bound((float("nan"), 1., 0.), (1., 1., 0.)) == float("inf")
