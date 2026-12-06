"""Plot two solver-produced layouts in equal physical coordinates, with no labels."""
import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["MPLCONFIGDIR"] = str(ROOT / ".cache/matplotlib")


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--output", required=True)
    parser.add_argument("--titles", nargs=2, default=["LP baseline", "Joint convex repair"])
    args = parser.parse_args()
    import numpy as np
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch, Rectangle

    left, right = np.load(ROOT / args.before), np.load(ROOT / args.after)
    layouts = [left["selected"], right["selected"]]
    flags = left["constraints"]
    if layouts[0].shape != layouts[1].shape:
        raise ValueError("Choose layouts with the same block count")
    max_corner = np.maximum(*[(b[:, :2] + b[:, 2:]).max(axis=0) for b in layouts])
    palette = plt.get_cmap("tab20")
    fig, axes = plt.subplots(1, 2, figsize=(12, 6), layout="constrained")
    for ax, boxes, title in zip(axes, layouts, args.titles):
        lo, hi = boxes[:, :2].min(0), (boxes[:, :2] + boxes[:, 2:]).max(0)
        area = float(np.prod(hi - lo))
        for i, (x, y, w, h) in enumerate(boxes):
            group = int(flags[i, 3])
            color = palette((group - 1) % 20) if group else "#e0e4e8"
            preplaced, fixed = flags[i, 1] != 0, flags[i, 0] != 0
            ax.add_patch(Rectangle((x, y), w, h, facecolor=color,
                                   edgecolor="#20252b" if preplaced or fixed else "#ffffff",
                                   linewidth=1.3 if preplaced else .6,
                                   hatch="///" if preplaced else None))
            if preplaced or w * h > area * .025:
                ax.text(x + w / 2, y + h / 2, str(i), ha="center", va="center", fontsize=6)
        ax.add_patch(Rectangle(lo, *(hi - lo), fill=False, edgecolor="#41566c", linestyle="--", linewidth=1))
        ax.set(xlim=(0, max_corner[0] * 1.03), ylim=(0, max_corner[1] * 1.03),
               title=f"{title}\nBounding-box area: {area:,.0f}", xlabel="x", ylabel="y")
        ax.set_aspect("equal")
        ax.grid(alpha=.1)
    fig.suptitle(f"{len(layouts[0])} blocks, identical allowed input; no reference layout is shown", fontsize=12)
    fig.legend(handles=[Patch(facecolor="white", edgecolor="black", hatch="///", label="Preplaced"),
                        Patch(facecolor="#e0e4e8", edgecolor="black", label="Fixed shape"),
                        Patch(facecolor=palette(0), label="Colors identify grouping constraints")],
               loc="outside lower center", ncol=3, fontsize=8)
    path = ROOT / args.output
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180)
    plt.close(fig)
    print(path)


if __name__ == "__main__":
    main()
