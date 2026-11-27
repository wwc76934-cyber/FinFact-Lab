"""Measure a cold local BGE-M3 load and one P0 dev workload on Windows CPU."""
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import math
import platform
from statistics import median
from time import perf_counter

from finfact_lab.sources import write_json
from p0_dev_inputs import QUADRANTS, REPORT, dev_records, make_inputs

OUTPUT = REPORT / "m5_bge_dev_timing.json"
GIB = 1024**3


class MemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
        *[(name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
            "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage",
            "PeakPagefileUsage", "PrivateUsage")],
    ]


def memory():
    get_process = ctypes.WinDLL("kernel32", use_last_error=True).GetCurrentProcess
    get_process.restype = wintypes.HANDLE
    read = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    read.argtypes = (wintypes.HANDLE, ctypes.POINTER(MemoryCounters), wintypes.DWORD)
    read.restype = wintypes.BOOL
    data = MemoryCounters()
    data.cb = ctypes.sizeof(data)
    if not read(get_process(), ctypes.byref(data), data.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return {key: getattr(data, attr) for key, attr in (
        ("working_set_bytes", "WorkingSetSize"), ("peak_working_set_bytes", "PeakWorkingSetSize"),
        ("private_bytes", "PrivateUsage"), ("peak_commit_bytes", "PeakPagefileUsage"))}


def distribution(values):
    return {"n": len(values), "p50_ms": 1e3 * median(values),
            "p95_ms": 1e3 * sorted(values)[math.ceil(.95 * len(values))-1], "max_ms": 1e3 * max(values)}


def load_bge(path):
    import torch
    from transformers import AutoModel, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, use_fast=True)
    model, info = AutoModel.from_pretrained(path, local_files_only=True, add_pooling_layer=False,
                                            torch_dtype=torch.float32, weights_only=True,
                                            output_loading_info=True)
    if info["missing_keys"] or info["mismatched_keys"] or info["error_msgs"]:
        raise ValueError(f"Checkpoint loading mismatch: {info}")
    model.eval()
    weights = torch.load(path / "colbert_linear.pt", map_location="cpu", weights_only=True)
    projection = torch.nn.Linear(weights["weight"].shape[1], weights["weight"].shape[0])
    projection.load_state_dict(weights)
    return tokenizer, model, projection.eval()


def encode_bge(tokenizer, model, projection, text):
    from torch.nn.functional import normalize

    inputs = tokenizer(text, truncation=False, return_tensors="pt")
    ids = inputs["input_ids"][0]
    size = len(ids)
    if size > 256 or size < 2 or ids[0] != tokenizer.cls_token_id or ids[-1] != tokenizer.eos_token_id:
        raise ValueError(f"Unexpected token limit or framing: {size}")
    hidden = model(**inputs).last_hidden_state[0]
    return normalize(hidden[0], dim=-1), normalize(projection(hidden[1:]), dim=-1), size


def main():
    before = memory()
    result = {"status": "starting", "scope": "P0_dev_only", "started_utc": datetime.now(timezone.utc).isoformat(),
              "memory_before_torch_import": before}
    # Preserve real failure evidence even when loading or benchmarking stops partway.
    write_json(OUTPUT, result)
    try:
        started = perf_counter()
        import torch
        import transformers
        from finfact_lab.bge_benchmark import FILES, REV, ROOT, verify_checkpoint
        result["import_s"] = perf_counter() - started
        torch.set_num_threads(4)
        torch.set_num_interop_threads(1)
        groups = [make_inputs(r) for r in dev_records()]
        start = perf_counter()
        verify_checkpoint()
        result["checkpoint_verification_s"] = perf_counter() - start
        result["configuration"] = {
            "model": "BAAI/bge-m3", "revision": REV, "checkpoint_files": FILES, "device": "cpu",
            "dtype": "float32", "threads": 4, "interop_threads": 1, "batch_size": 1,
            "max_tokens": 256, "torch": str(torch.__version__), "transformers": transformers.__version__,
            "python": platform.python_version(), "cpu": platform.processor(), "groups": len(groups),
            "cache": "local weights only, no precomputed embeddings", "heads": ["B05", "B06"],
        }
        result["memory_before_cold_load"] = memory()
        result["status"] = "loading"
        write_json(OUTPUT, result)
        start = perf_counter()
        encoder = load_bge(ROOT)
        result.update(status="running", cold_load_s=perf_counter()-start, memory_after_cold_load=memory())
        write_json(OUTPUT, result)
        forwards, dense_times, maxsim_times, tokens, group_times = [], [], [], [], []

        def encode(text):
            start = perf_counter()
            dense, multi, size = encode_bge(*encoder, text)
            forwards.append(perf_counter()-start)
            tokens.append(size)
            return dense, multi

        start = perf_counter()
        with torch.inference_mode():
            for index, record in enumerate(groups, 1):
                group_started = perf_counter()
                refs = [encode(record["candidates"][side]) for side in record["display"]]
                for quadrant in QUADRANTS:
                    q, qm = encode(record["queries"][quadrant])
                    for d, dm in refs:
                        score_started = perf_counter()
                        dense = torch.dot(q, d).item()
                        dense_times.append(perf_counter()-score_started)
                        score_started = perf_counter()
                        maxsim = (qm @ dm.T).amax(dim=1).mean().item()
                        maxsim_times.append(perf_counter()-score_started)
                        if not math.isfinite(dense) or not math.isfinite(maxsim):
                            raise ValueError("Nonfinite B05/B06 score")
                group_times.append(perf_counter()-group_started)
                result.update(groups_completed=index, group_seconds=group_times, memory_latest=memory())
                write_json(OUTPUT, result)
        elapsed = perf_counter()-start
        peak = memory()
        result.update(
            status="complete", workload_s=elapsed, shared_forward_count=len(forwards),
            max_input_tokens=max(tokens), input_truncations=0, encoding=distribution(forwards),
            group_end_to_end=distribution(group_times), b05_dense_fixed_vectors=distribution(dense_times),
            b06_maxsim_fixed_vectors=distribution(maxsim_times), final_memory=peak,
            peak_working_set_gib=peak["peak_working_set_bytes"]/GIB,
            peak_commit_gib=peak["peak_commit_bytes"]/GIB,
            m6_gpu_latency_trigger=max(group_times)>300, m6_threshold_seconds_per_group=300,
            memory_definition="Win32 process-lifetime PeakWorkingSetSize (resident RAM) and PeakPagefileUsage (commit).",
            cold_load_definition="New Python process, no loaded model; OS disk cache may be warm after SHA verification.",
        )
        print(f'Cold load {result["cold_load_s"]:.3f}s, dev workload {elapsed:.3f}s, '
              f'peak resident {result["peak_working_set_gib"]:.3f} GiB')
    except Exception as exc:
        result.update(status="failed", error=f"{type(exc).__name__}: {exc}", final_memory=memory())
        raise
    finally:
        write_json(OUTPUT, result)


if __name__ == "__main__":
    main()
