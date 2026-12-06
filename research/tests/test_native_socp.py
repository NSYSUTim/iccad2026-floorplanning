"""Independent CVXPY expression model validates the hand-assembled conic matrix."""
from pathlib import Path

import numpy as np
import pytest

from scripts.run_robustness import synthetic_input
from solvers.trinity_adapter import input_instance, shelf_fallback
from solvers.joint_socp import prepare_problem, solve_cvxpy
from solvers.native_socp import solve_native
from test_solver_contract import example


@pytest.mark.parametrize("kind", ["immutable", "grouped", "public120"])
def test_native_cone_matches_independent_reference_objective(kind):
    if kind == "immutable":
        inst = input_instance(*example())
        raw = shelf_fallback(inst)
    elif kind == "grouped":
        inst = input_instance(*synthetic_input(21, 7001, mode="soft"))
        raw = shelf_fallback(inst)
    else:
        path = Path(__file__).resolve().parents[1] / "results/trinity_flagship_v3_smoke/stages/case_0003_n120.npz"
        if not path.exists():
            pytest.skip("Optional solver-produced 120-block regression stage is absent")
        saved = np.load(path)
        empty = np.empty((0, 3))
        inst = input_instance(120, saved["area_targets"], empty, empty, np.empty((0, 2)),
                              saved["constraints"], saved["target_positions"])
        raw = saved["raw"][0]
    boxes, rel, abut, _ = prepare_problem(inst, raw)
    reference, ref_info = solve_cvxpy(inst, boxes, rel, abut)
    native, info = solve_native(inst, boxes, rel, abut)
    assert reference is not None, ref_info
    assert native is not None, info
    assert info["objective"] == pytest.approx(ref_info["objective"], rel=2e-6, abs=1e-5)
    area = np.prod(native[inst.is_soft, 2:], axis=1)
    assert np.all(area >= inst.area_targets[inst.is_soft] * (1 - 1e-6))
    np.testing.assert_allclose(native[inst.is_preplaced], inst.target_positions[inst.is_preplaced], atol=1e-6)
