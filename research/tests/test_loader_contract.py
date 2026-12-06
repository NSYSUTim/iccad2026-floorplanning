"""The official loader scans class names; imported bases must not shadow entrypoints."""
from pathlib import Path

import pytest
from iccad2026_evaluate import ContestEvaluator
from solvers import trinity_adapter


@pytest.mark.parametrize("entry", ["joint_prior.py", "joint_direct_prior.py", "joint_retry.py", "joint_direct.py", "joint_exact.py", "joint_wire_polish.py", "joint_wire_ordered.py"])
def test_official_loader_selects_the_declared_optimizer(entry, monkeypatch):
    # Class selection is tested without loading a model or performing any solve.
    monkeypatch.setattr(trinity_adapter.TrinityModelOptimizer, "__init__", lambda self, verbose=False: None)
    path = Path(__file__).resolve().parents[1] / "solvers" / entry
    optimizer = ContestEvaluator(verbose=False)._load_optimizer(str(path))
    assert type(optimizer).__module__ == "optimizer_module"
    assert type(optimizer).__name__ == "MyOptimizer"
    if "prior" in entry:
        assert not isinstance(optimizer, trinity_adapter.TrinityModelOptimizer)
