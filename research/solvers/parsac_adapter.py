"""PARSAC initialization through persistent WSL, then exact-area Trinity corrections."""
import atexit
import json
import os
import subprocess
from pathlib import Path

import numpy as np
import torch

from solvers.trinity_adapter import TrinityPriorOptimizer, _check_input_only, shelf_fallback
from trinity.floorplan.parameterize import xywh_to_z

ROOT = Path(__file__).resolve().parents[1]


def decode_engine_positions(raw, units):
    """The native API returns (x,y,w,h,actual_boundary), verified from getBlockPos."""
    array = np.asarray(raw, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] < 4:
        raise ValueError("Unexpected PARSAC position schema")
    return array[:, :4] / units


class PARSACOptimizer(TrinityPriorOptimizer):
    worker_script = "scripts/parsac_worker.py"
    lock_mib_shapes = False

    def __init__(self, verbose=False):
        super().__init__(verbose)
        if os.name != "nt":
            raise RuntimeError("This adapter currently starts the project's Ubuntu WSL worker")
        self.log = (ROOT / "results/parsac_worker.log").open("ab")
        linux_root = "/mnt/" + ROOT.drive[0].lower() + ROOT.as_posix()[2:]
        self.worker = subprocess.Popen(
            [r"C:\Windows\System32\wsl.exe", "-d", "Ubuntu", "--cd", str(ROOT), "--",
             linux_root + "/.venv-parsac/bin/python", "-u", self.worker_script],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
            text=True, encoding="utf-8", bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW)
        hello = self.worker.stdout.readline()
        if not hello:
            raise RuntimeError("PARSAC worker did not start; see results/parsac_worker.log")
        ready = json.loads(hello)
        if not ready.get("ready") or not ready.get("weighted"):
            raise RuntimeError(f"PARSAC weighted worker unavailable: {ready}")
        atexit.register(self.close)

    def close(self):
        worker = getattr(self, "worker", None)
        if worker is not None and worker.poll() is None:
            worker.stdin.close()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.terminate()
        if hasattr(self, "log") and not self.log.closed:
            self.log.close()

    def initial_latents(self, inst):
        _check_input_only(inst)
        # The original engine uses integer geometry. It is an initializer only;
        # the common correction pipeline restores exact areas and immutable inputs.
        initial = shelf_fallback(inst)
        locked = inst.is_fixed | inst.is_preplaced
        if self.lock_mib_shapes:
            locked = locked.copy()
            for group in np.unique(inst.mib_id[inst.mib_id > 0]):
                members = np.flatnonzero(inst.mib_id == group)
                if len(members) > 1 and np.ptp(inst.area_targets[members]) < 1e-8:
                    anchors = members[locked[members]]
                    first = anchors[0] if len(anchors) else members[0]
                    initial[members, 2:] = initial[first, 2:]
                    locked[members] = True
        units = min(100.0, np.sqrt((2**30) / max(float(np.prod(initial[:, 2:], axis=1).sum()), 1)))
        sizes = np.maximum(1, np.rint(initial[:, 2:] * units)).astype(int)
        positions = np.maximum(0, np.rint(inst.target_positions[:, :2] * units)).astype(int)
        blocks = [[int(sizes[i, 0]), int(sizes[i, 1]), int(inst.boundary_code[i]),
                   int(inst.cluster_id[i]), 0, int(locked[i]),
                   int(inst.is_preplaced[i]), int(positions[i, 0]), int(positions[i, 1])]
                  for i in range(inst.block_count)]
        nets = [[int(i), int(j)] for i, j, _ in inst.b2b]
        nets.extend([[int(block), inst.block_count + int(pin)] for pin, block, _ in inst.p2b])
        weights = inst.b2b[:, 2].tolist() + inst.p2b[:, 2].tolist()
        request = {"blocks": blocks, "nets": nets, "weights": weights,
                   "pins": np.rint(inst.pins_pos * units).astype(int).tolist(),
                   "seed": int(inst._rng.integers(1, 2**30)),
                   "steps": int(os.environ.get("FLOORPLAN_PARSAC_STEPS", "1000"))}
        self.worker.stdin.write(json.dumps(request) + "\n")
        self.worker.stdin.flush()
        line = self.worker.stdout.readline()
        if not line:
            raise RuntimeError("PARSAC worker exited during solve; see parsac_worker.log")
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(reply["error"])
        boxes = decode_engine_positions(reply["positions"], units)
        z = xywh_to_z(boxes, inst.area_targets, inst.s)
        return torch.as_tensor(np.repeat(z[None], self.samples, axis=0),
                               dtype=torch.float32, device=self.device)
