"""Input-only normalization for an experimental wirelength-aware conic model."""
import numpy as np


def wire_scale_for(inst, boxes):
    centers = (boxes[:, :2] + boxes[:, 2:] / 2) / inst.s
    total = 0.
    for i, j, weight in inst.b2b:
        total += float(weight) * np.abs(centers[int(i)] - centers[int(j)]).sum()
    for pin, block, weight in inst.p2b:
        total += float(weight) * np.abs(centers[int(block)] - inst.pins_pos[int(pin)] / inst.s).sum()
    return max(float(total), 1e-6)
