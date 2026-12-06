"""Plot raw per-case costs/times from saved original Intel evaluator results."""
import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["MPLCONFIGDIR"] = str(ROOT / ".cache/matplotlib")


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("experiments", nargs="+")
    parser.add_argument("--labels", nargs="+")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if args.labels and len(args.labels) != len(args.experiments):
        parser.error("Provide one label for every experiment")
    fig, axes = plt.subplots(2, 1, figsize=(11, 7), sharex=True, layout="constrained")
    labels = args.labels or args.experiments
    shared = None
    for name, label in zip(args.experiments, labels):
        result = json.loads((ROOT / "results" / name / "official_result.json").read_text(encoding="utf-8"))
        cases = sorted(result["test_results"], key=lambda x: x["block_count"])
        ids = {c["test_id"] for c in cases}
        if shared is not None and ids != shared:
            raise ValueError("Only compare the same complete case set")
        shared = ids
        n = [c["block_count"] for c in cases]
        axes[0].plot(n, [c["cost"] for c in cases], lw=1, marker=".", ms=3,
                     label=f"{label}: {result['total_score']:.4f}")
        axes[1].plot(n, [c["runtime_seconds"] for c in cases], lw=1, marker=".", ms=3,
                     label=f"{label}: {sum(c['runtime_seconds'] for c in cases):.1f} s total")
    axes[0].axhline(1, color="gray", ls="--", lw=.8)
    axes[0].set_ylabel("Official local case cost (lower is better)")
    axes[0].set_ylim(bottom=.95)
    axes[1].set_ylabel("CPU solve seconds (log scale)")
    axes[1].set_yscale("log")
    axes[1].set_xlabel("Number of blocks")
    for axis in axes:
        axis.grid(alpha=.2)
        axis.legend(fontsize=8, loc="upper left")
    fig.suptitle(f"Intel official evaluator: {len(shared)} public validation cases\n"
                 "Unmodified local RuntimeFactor = 1; desktop CPU times, not contest leaderboard times", fontsize=12)
    destination = ROOT / args.output
    destination.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(destination, dpi=160)
    plt.close(fig)
    print(destination)


if __name__ == "__main__":
    main()
