"""Download selected author releases before evaluation; never download inside solve()."""

import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["HF_HOME"] = str(ROOT / ".cache/huggingface")


def main():
    from huggingface_hub import HfApi, snapshot_download

    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--scale", default="d192")
    args = parser.parse_args()
    repo = "KBlueLeaf/Trinity"
    info = HfApi().model_info(repo)
    destination = ROOT / "models" / "Trinity"
    path = snapshot_download(repo, revision=info.sha,
                             allow_patterns=[f"{args.scale}/config.json",
                                             f"{args.scale}/model.safetensors"],
                             local_dir=destination)
    model_dir = Path(path) / args.scale
    for filename in ("config.json", "model.safetensors"):
        if not (model_dir / filename).is_file():
            raise FileNotFoundError(f"Author release missing: {model_dir / filename}")
    (model_dir / "hub_revision.txt").write_text(info.sha + "\n", encoding="utf-8")
    print(f"Downloaded {repo}@{info.sha}, scale={args.scale}, path={model_dir}")


if __name__ == "__main__":
    main()
