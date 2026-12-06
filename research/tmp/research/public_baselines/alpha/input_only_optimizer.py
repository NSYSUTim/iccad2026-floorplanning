"""Unchanged contest Alpha-FloorPlan; clone tensors to protect caller inputs."""
import importlib.util
from pathlib import Path

path = Path(__file__).with_name("op_src.py")
spec = importlib.util.spec_from_file_location("related_alpha_upstream", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class MyOptimizer(module.ContestOptimizer):
    def solve(self, *args, **kwargs):
        return super().solve(*(v.clone() if hasattr(v, "clone") else v for v in args),
                             **{k: v.clone() if hasattr(v, "clone") else v
                                for k, v in kwargs.items()})
