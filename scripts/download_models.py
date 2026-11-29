"""Install only the model files used by the singer and verify each SHA-256."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote
from zipfile import ZipFile

from verify_models import ROOT, digest


def valid(path, item):
    return path.is_file() and path.stat().st_size == item["bytes"] and digest(path) == item["sha256"]


def fetch(url, target, checksum, size=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    if partial.exists() and (size is None or partial.stat().st_size == size):
        if digest(partial) == checksum:
            partial.replace(target)
            return
    opts = ["curl", "--fail", "--location", "--retry", "3", "--connect-timeout", "25",
            "--progress-bar" if sys.stderr.isatty() else "--silent", "--show-error", "--output", str(partial)]
    print("Downloading", target.name, flush=True)
    result = subprocess.run([*opts, "--continue-at", "-", "--write-out", "%{http_code}", url],
                            stdout=subprocess.PIPE, text=True)
    # Some release/CDN endpoints cannot resume a partial response.
    if (result.returncode in (33, 36) or result.stdout == "416") and partial.exists():
        partial.unlink()
        subprocess.run([*opts, url], check=True)
    else:
        result.check_returncode()
    if digest(partial) != checksum:
        partial.unlink()
        raise ValueError(f"SHA-256 mismatch for {target.name}, run the installer again")
    partial.replace(target)


def unpack_members(archive, dest, items):
    # The locked filenames choose the destinations, never paths from the archive.
    with ZipFile(archive) as package, TemporaryDirectory(dir=dest) as directory:
        for item in items:
            name = item["path"]
            matches = [p for p in package.infolist() if Path(p.filename).name == name and not p.is_dir()]
            if len(matches) != 1 or matches[0].file_size != item["bytes"]:
                raise ValueError(f"Missing or ambiguous archive entry for {name}")
            tmp = Path(directory) / name
            with package.open(matches[0]) as src, tmp.open("wb") as out:
                shutil.copyfileobj(src, out)
            if not valid(tmp, item):
                raise ValueError(f"Archive member checksum mismatch: {name}")
        for item in items:
            (Path(directory) / item["path"]).replace(dest / item["path"])


def install(row, root):
    source = row["source"]
    dest = (ROOT if source["type"] == "trained_adapter" else root) / row["root"]
    missing = []
    for item in row["files"]:
        path = dest / item["path"]
        if path.exists() and not valid(path, item):
            raise ValueError(f"Unexpected file at {path}; move it aside before retrying")
        if not path.exists():
            missing.append(item)
    if not missing:
        print("Verified", row["id"], flush=True)
        return
    if source["type"] == "trained_adapter":
        raise ValueError("Fetch the bundled V134 adapter with git lfs pull")
    dest.mkdir(parents=True, exist_ok=True)
    if source["type"] == "zip":
        archive = dest / "release.zip"
        if not archive.exists() or digest(archive) != source["official_sha256"]:
            fetch(source["official_url"], archive, source["official_sha256"])
        unpack_members(archive, dest, missing)
        archive.unlink()
        return
    endpoint = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    for item in missing:
        name = item["path"]
        if source["type"] == "huggingface":
            relative = "/".join(filter(None, [source.get("subfolder"), name]))
            url = f"{endpoint}/{source['repo']}/resolve/{source['revision']}/{quote(relative)}"
        else:
            url = source["url"]
        fetch(url, dest / name, item["sha256"], item["bytes"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(os.environ.get("UTAWEAVE_RUNTIME", ROOT / ".runtime")) / "models")
    args = parser.parse_args()
    for row in json.loads((ROOT / "manifests/models.lock.json").read_bytes())["models"]:
        install(row, args.root)
