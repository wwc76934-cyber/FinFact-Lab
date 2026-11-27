"""Resume BGE-M3 from Hugging Face in a bounded Windows CPU session."""
import argparse
import concurrent.futures
import hashlib
import os
import shutil
import subprocess
import time
from pathlib import Path

REV = "5617a9f61b028005a4858fdac845db406aefb181"
BASE = f"https://huggingface.co/BAAI/bge-m3/resolve/{REV}/"
FOLDER = Path(".cache/bge-m3") / REV
TOTAL = 2271145830
CHUNK = 8 * 1024 * 1024
SHA256 = "b5e0ce3470abf5ef3831aa1bd5553b486803e83251590ab7ff35a117cf6aad38"


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=900, choices=range(30, 1501), metavar="30..1500")
    parser.add_argument("--from-end", action="store_true",
                        help="backfill missing ranges from the end while a forward transfer runs")
    args = parser.parse_args()
    deadline = time.monotonic() + args.seconds
    ranges = FOLDER / "ranges"
    ranges.mkdir(parents=True, exist_ok=True)
    target = FOLDER / "pytorch_model.bin"
    for name in ("config.json", "special_tokens_map.json", "tokenizer_config.json", "tokenizer.json",
                 "sentencepiece.bpe.model", "colbert_linear.pt"):
        path = FOLDER / name
        if not path.exists():
            tmp = path.with_suffix(".fetching")
            remaining = int(deadline - time.monotonic())
            if remaining <= 0:
                raise SystemExit("Time budget reached, cache retained")
            subprocess.run(["curl.exe", "-fsSL", "--connect-timeout", "10", "--max-time", str(remaining),
                            BASE+name, "-o", str(tmp)], check=True)
            tmp.replace(path)
    fetch_ranges(target, BASE + "pytorch_model.bin", TOTAL, SHA256, ranges, deadline, 6, args.from_end)


def fetch_ranges(target, url, total, expected_sha, ranges, deadline, workers, from_end=False, *, ranges_only=False):
    ranges.mkdir(parents=True, exist_ok=True)
    if not ranges_only and target.exists() and checksum(target) == expected_sha:
        print("Checkpoint already present")
        return

    def fetch(start):
        end = min(start + CHUNK, total) - 1
        part = ranges / str(start)
        if part.exists() and part.stat().st_size == end-start+1:
            return True
        # Retain interrupted bytes, including files from the earlier bootstrap
        # download. Confirm their boundary against the upstream range before use.
        old = []
        for path in ranges.glob(str(start)+".*"):
            if path.suffix in (".tmp", ".prefix", ".fetching"):
                try:
                    info = path.stat()
                except FileNotFoundError:
                    continue
                if 4096 < info.st_size < end-start+1 and time.time()-info.st_mtime > 8:
                    old.append((info.st_size, path))
        prefix = b""
        if old:
            try:
                prefix = max(old)[1].read_bytes()
            except FileNotFoundError:
                pass
        tmp = part.with_suffix(f".{os.getpid()}.tail")
        retained = part.with_suffix(f".{os.getpid()}.prefix")
        for attempt in range(3):
            remaining = int(deadline - time.monotonic())
            if remaining < 5:
                return False
            if part.is_file():
                return True
            overlap = min(len(prefix), 4096)
            offset = start + len(prefix) - overlap
            response = subprocess.run(["curl.exe", "-fsSL", "--connect-timeout", "10", "--max-time",
                                       str(min(240, remaining)), "--range", f"{offset}-{end}", "-o", str(tmp),
                                       "-w", "%{http_code} %{header_json}",
                                       url+f"?start={offset}&end={end}&retry={attempt}"],
                                      capture_output=True)
            if (not response.stdout.startswith(b"206") or
                    f"bytes {offset}-{end}/{total}".encode() not in response.stdout or not tmp.exists()):
                continue
            tail = tmp.read_bytes()
            if overlap and tail[:overlap] != prefix[-overlap:]:
                prefix = b""
                continue
            if not overlap < len(tail) <= end-offset+1:
                continue
            prefix += tail[overlap:]
            retained.write_bytes(prefix)
            if len(prefix) == end-start+1:
                os.replace(retained, part)
                return True
        return False

    starts = list(range(0, total, CHUNK))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(fetch, reversed(starts) if from_end else starts))
    completed = sum((ranges / str(s)).is_file() and (ranges / str(s)).stat().st_size == min(CHUNK, total - s)
                    for s in starts)
    print(f"{completed}/{len(starts)} complete byte ranges")
    if ranges_only:
        return
    if completed < len(starts):
        raise SystemExit("Partial download saved; rerun this command to resume")
    tmp = target.with_suffix(f".{os.getpid()}.assembling")
    with tmp.open("wb") as output:
        for start in starts:
            with (ranges / str(start)).open("rb") as part:
                shutil.copyfileobj(part, output)
    if checksum(tmp) != expected_sha:
        raise ValueError("Assembled file differs from pinned upstream LFS SHA-256")
    if target.exists() and checksum(target) == expected_sha:
        tmp.unlink()
    else:
        tmp.replace(target)
    print("Verified full backbone")


if __name__ == "__main__":
    main()
