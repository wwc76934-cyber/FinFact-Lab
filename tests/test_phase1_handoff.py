import ast
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

HERE = Path("handoffs/phase1")


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_archive_and_unexecuted_notebook():
    meta = json.loads((HERE/"package_manifest.json").read_bytes())
    archive = HERE/meta["archive"]
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == meta["sha256"]
    with ZipFile(archive) as package:
        assert package.testzip() is None
        for name, expected in meta["files"].items():
            assert hashlib.sha256(package.read(name)).hexdigest() == expected
        for name in ("launch.py", "runner.py", "requirements.lock"):
            assert (HERE/name).read_bytes() == package.read(name)
    nb = json.loads((HERE/"run_colab.ipynb").read_bytes())
    cell, = [c for c in nb["cells"] if c["cell_type"]=="code"]
    code = "".join(cell["source"])
    ast.parse(code)
    assert cell["outputs"] == [] and cell["execution_count"] is None and meta["sha256"] in code


def test_cu_allowance_persists_prior_reservations():
    launch = module("finfact_budget_offline",HERE/"launch.py")
    for rate, spent, reserved in ((4,0,0),(20,3,4),(2,8,8.6),(0,0,1)):
        start, reserve, seconds = launch.allowance(rate,spent,reserved)
        assert start == max(spent,reserved)
        assert start+reserve <= 9 and 30 <= seconds <= 1500
        assert rate*(seconds+60)/3600 <= reserve+1e-12
    for params in ((float("nan"),0,0),(-1,0,0),(1,0,9),(300,8.9,0)):
        with pytest.raises(ValueError):
            launch.allowance(*params)


def test_return_aggregation_on_archived_cpu_scores(tmp_path):
    # Exercise the return schema with genuinely observed B03 scores. No checkpoint
    # is loaded and no neural result is created.
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    with ZipFile(HERE/"finfact_phase1_colab.zip") as package:
        package.extractall(tmp_path/"bundle")
    runner = module("finfact_handoff_check", tmp_path/"bundle"/"runner.py")
    manifest, groups = runner.load_inputs("all")
    assert len(groups)==64 and len(runner.load_inputs("common15")[1])==15
    out = tmp_path/"return"
    runner.write_json(out/"config.json",{"signature":"offline-cpu-regression"})
    originals = {r["group_id"]:r for r in runner.read(runner.HERE/"rules.json") if r["model"]=="B03"}
    for g in groups:
        old = originals[g["group_id"]]
        score = runner.score_row("B03",g,float(old["pos_score"]),float(old["neg_score"]))
        runner.write_json(out/"groups"/"B03"/(g["group_id"]+".json"),
                          dict(signature="offline-cpu-regression",scores=[score],events=[]))
    runner.aggregate(out,manifest,groups,["B03"])
    with (out/"results.csv").open(encoding="utf8",newline="") as f:
        rows = list(csv.DictReader(f))
    assert {r["split"]:int(r["n"]) for r in rows if r["category"]=="ALL"} == {"dev":26,"test":38,"test_common15":15}
    assert all(float(r["strict_delta_pp_vs_B03"]) == 0 for r in rows)
