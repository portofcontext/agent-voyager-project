"""Download and verify the pinned native CLI into a development directory."""

import argparse
import hashlib
import json
import platform
import tarfile
import tempfile
import urllib.request
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    machine = {"x86_64": "amd64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())
    target = f"{platform.system().lower()}_{machine}"
    catalog = json.loads(Path(__file__).with_name("runtime.json").read_text())
    if target not in catalog:
        parser.error(f"No pinned download for {target}")
    release = catalog[target]
    args.directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        archive = Path(directory) / "runtime.tar.gz"
        urllib.request.urlretrieve(release["url"], archive)
        if hashlib.sha512(archive.read_bytes()).hexdigest() != release["sha512"]:
            raise ValueError("Antigravity download checksum mismatch")
        with tarfile.open(archive) as contents:
            contents.extractall(args.directory, filter="data")
    print(args.directory.resolve() / "antigravity")


if __name__ == "__main__":
    main()
