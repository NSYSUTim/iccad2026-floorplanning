"""Author's paper sampling setting: free ODE sampling, then input-only corrections."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solvers import trinity_adapter as _adapter


class MyOptimizer(_adapter.TrinityModelOptimizer):
    def __init__(self, verbose=False):
        super().__init__(verbose)
        self.placer = self.model.placer(
            samples=self.samples, refiner=None,
            num_steps=int(os.environ.get("FLOORPLAN_SAMPLING_STEPS", "8")),
            projections=[], legalize_workers=0)
