"""Offline data-loader cross-check; references remain in test code, never solvers."""
from pathlib import Path

import numpy as np
import pytest
import torch

from iccad2026_evaluate import ContestEvaluator
from solvers.trinity_adapter import input_instance
from trinity.floorplan.data.floorset import parse_layout

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("n", [21, 60, 120])
def test_official_input_matches_author_loader(n):
    folder = ROOT / "data/LiteTensorDataTest" / f"config_{n}"
    if not folder.exists():
        pytest.skip("Validation archive has not been extracted")
    raw, b2b, p2b, pins = torch.load(folder / "litedata_1.pth")[0]
    metrics, polygons = torch.load(folder / "litelabel_1.pth")[0]
    native = parse_layout(raw, b2b, p2b, pins, metrics, polygons)
    flags = raw[:n, 1:6]
    _, complete = ContestEvaluator(verbose=False)._extract_baseline(
        0, (polygons, metrics), b2b, p2b, pins, n)
    masked = torch.full((n, 4), -1.0)
    for i in range(n):
        if flags[i, 1] != 0:
            masked[i] = torch.tensor(complete[i])
        elif flags[i, 0] != 0:
            masked[i, 2:] = torch.tensor(complete[i][2:])
    adapted = input_instance(n, raw[:, 0], b2b, p2b, pins, flags, masked)
    for field in ("area_targets", "constraints", "target_positions", "b2b", "p2b", "pins_pos"):
        np.testing.assert_allclose(getattr(adapted, field), getattr(native, field), atol=1e-6)
    assert adapted.gt_positions is adapted.metrics is None
