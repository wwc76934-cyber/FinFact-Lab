"""Recover missing public inputs from the recorded URLs. Never replace an existing input."""
import hashlib
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

from .sources import RAW, load

def obtain(entry):
    path = RAW / entry["path"]
    def checked(blob):
        if len(blob) != entry["bytes"] or hashlib.sha256(blob).hexdigest() != entry["sha256"]:
            raise ValueError(f"Snapshot mismatch for {path}. The existing data and manifest are preserved.")
    if path.exists():
        checked(path.read_bytes())
        return "verified"
    with urlopen(entry["url"], timeout=90) as response:
        blob = response.read()
    checked(blob)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(blob)
    try:
        try:
            os.link(temp.name, path)
        except FileExistsError:
            checked(path.read_bytes())
    finally:
        Path(temp.name).unlink()
    return "downloaded"

if __name__ == "__main__":
    from collections import Counter
    print(dict(Counter(obtain(r) for r in load(Path("data/manifests/phase0_sources.json")))))
