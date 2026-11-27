"""Resume pinned Qwen weights into the local HF cache and verify the upstream file IDs."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from fetch_bge import checksum, fetch_ranges
from finfact_lab.sources import write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("method", choices=("B04", "B07"))
    parser.add_argument("--seconds", type=int, default=900, choices=range(30, 1801), metavar="30..1800")
    parser.add_argument("--workers", type=int, default=20, choices=range(1, 33), metavar="1..32")
    parser.add_argument("--ranges-only", action="store_true",
                        help="Resume the weight ranges without assembly or whole-file verification")
    args = parser.parse_args()
    started = time.monotonic()
    deadline = started + args.seconds
    repo, rev = {
        "B04": ("Qwen/Qwen3-Embedding-0.6B", "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"),
        "B07": ("Qwen/Qwen3-Reranker-0.6B", "e61197ed45024b0ed8a2d74b80b4d909f1255473"),
    }[args.method]
    base = f"https://huggingface.co/{repo}/resolve/{rev}/"
    work = Path(".cache/qwen-cpu") / rev
    dest = Path(".cache/phase1-hf/hub") / ("models--"+repo.replace("/", "--")) / "snapshots" / rev
    work.mkdir(parents=True, exist_ok=True)

    def download(url, path):
        remaining = int(deadline - time.monotonic())
        if remaining < 1:
            raise SystemExit("Time budget reached; resume with the same command")
        tmp = path.with_suffix(".fetching")
        subprocess.run(["curl.exe", "-fsSL", "--retry", "2", "--connect-timeout", "10", "--max-time",
                        str(remaining), "-o", str(tmp), url], check=True, timeout=remaining+1)
        tmp.replace(path)

    tree = work / "tree.json"
    if not tree.exists():
        download(f"https://huggingface.co/api/models/{repo}/tree/{rev}", tree)
    files = {row["path"]:row for row in json.loads(tree.read_bytes()) if row["type"] == "file"}
    if args.ranges_only:
        weight = files["model.safetensors"]
        fetch_ranges(dest / weight["path"], base + weight["path"], weight["size"], weight["lfs"]["oid"],
                     work / "ranges", deadline, args.workers, ranges_only=True)
        return

    dest.mkdir(parents=True, exist_ok=True)

    def fetch_file(name):
        path = dest / name
        file = files[name]
        expected = file.get("lfs", file)["oid"]
        if name == "model.safetensors":
            fetch_ranges(path, base+name, file["size"], expected, work/"ranges", deadline, args.workers)
        elif not path.is_file():
            prior = Path(".cache/qwen-reranker-tokenizer.json")
            if name == "tokenizer.json" and prior.is_file() and checksum(prior) == expected:
                os.link(prior, path)
            else:
                download(base+name, path)
        if len(expected) == 64:
            observed = checksum(path)
        else:
            blob = path.read_bytes()
            observed = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob).hexdigest()
        if observed != expected or path.stat().st_size != file["size"]:
            raise ValueError(f"File failed pinned verification: {path}")
        return name, dict(bytes=path.stat().st_size, upstream_id=expected, observed_id=observed)

    names = ["model.safetensors", "config.json", "tokenizer.json", "tokenizer_config.json"]
    names += [n for n in ("special_tokens_map.json", "vocab.json", "merges.txt") if n in files]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        receipt = dict(pool.map(fetch_file, names))
    write_json(work/"verified.json", dict(repo=repo, revision=rev, snapshot=dest.as_posix(), files=receipt,
                                         download_and_verification_s=time.monotonic()-started))
    print(f"Verified {args.method} snapshot at {dest}", flush=True)


if __name__ == "__main__":
    main()
