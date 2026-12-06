import numpy as np
import torch

from solvers import astra_joint_exact as astra_module
from solvers.trinity_adapter import input_instance


def test_astra_gets_exact_official_dtypes_and_keeps_a_better_legal_incumbent(monkeypatch):
    args = (2, torch.ones(2, dtype=torch.float64),
            torch.tensor([[-1., -1., -1.]], dtype=torch.float64),
            torch.empty((0, 3), dtype=torch.float64), torch.tensor([[.5, .5]], dtype=torch.float64),
            torch.zeros((2, 5), dtype=torch.float64), torch.full((2, 4), -1., dtype=torch.float64))
    original = [t.clone() for t in args[1:]]
    raw = np.array([[0., 0., 1., 1.], [1., 0., 1., 1.]])
    observed = {}

    class Recorder:
        def solve(self, *values):
            observed["dtype"] = values[1].dtype
            observed["padded_b2b"] = values[2].clone()
            values[1][0] = 9.  # Third-party mutation must not affect caller input.
            return raw.tolist()

    def fake_backend(self, *values, **kwargs):
        self.last_instance = input_instance(*values)
        self.last_raw_candidates, _, _ = self.generate_raw(self.last_instance)
        self.calls = 1
        worse = raw.copy()
        worse[1, 0] = 10.  # Same legality, larger outline, no quality advantage.
        return worse.tolist()

    monkeypatch.setattr(astra_module._exact.MyOptimizer, "solve", fake_backend)
    monkeypatch.delenv("FLOORPLAN_PROFILE_PATH", raising=False)
    monkeypatch.delenv("FLOORPLAN_STAGES_DIR", raising=False)
    optimizer = object.__new__(astra_module.MyOptimizer)
    optimizer.astra = Recorder()
    result = optimizer.solve(*args)
    assert observed["dtype"] == torch.float64
    torch.testing.assert_close(observed["padded_b2b"], args[2])
    for actual, before in zip(args[1:], original):
        torch.testing.assert_close(actual, before)
    np.testing.assert_array_equal(result, raw)
    assert optimizer._official_args is None
    assert not hasattr(optimizer, "model")
