"""Fetch pinned inference code. Leave existing or interrupted user checkouts intact."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def bootstrap(destination, names=None):
    rows = json.loads((ROOT / "manifests/upstreams.lock.json").read_bytes())["upstreams"]
    unknown = set(names or ()) - {row["name"] for row in rows}
    if unknown:
        raise ValueError(f"Unknown upstream: {', '.join(sorted(unknown))}")
    destination.mkdir(parents=True, exist_ok=True)
    for row in rows:
        if names and row["name"] not in names:
            continue
        path = destination / row["name"]
        revision = row["revision"]
        if path.exists():
            git = ["git", "-C", str(path)]
            head = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
            changes = subprocess.check_output([*git, "status", "--porcelain", "--untracked-files=no"])
            if head != revision or changes:
                raise ValueError(f"Existing checkout differs from manifest: {path}")
        else:
            # Publish the checkout only after fetch succeeds so a retry can start cleanly.
            with TemporaryDirectory(dir=destination) as tmp:
                checkout = Path(tmp) / "checkout"
                subprocess.run(["git", "init", "--quiet", str(checkout)], check=True)
                git = ["git", "-C", str(checkout)]
                subprocess.run([*git, "remote", "add", "origin", row["url"]], check=True)
                subprocess.run([*git, "sparse-checkout", "init", "--cone"], check=True)
                subprocess.run([*git, "sparse-checkout", "set", *row["directories"]], check=True)
                subprocess.run([*git, "fetch", "--depth=1", "--filter=blob:none", "origin", revision], check=True)
                subprocess.run([*git, "checkout", "--quiet", "--detach", revision], check=True)
                checkout.rename(path)
        print(row["name"], revision, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    state = Path(os.environ.get("UTAWEAVE_RUNTIME", ROOT / ".runtime"))
    parser.add_argument("--out", type=Path, default=state / "vendor")
    parser.add_argument("--only", nargs="+")
    args = parser.parse_args()
    bootstrap(args.out, args.only)
