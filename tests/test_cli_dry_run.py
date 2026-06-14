import json
import os
from pathlib import Path
import subprocess
import sys


def test_cli_dry_run(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    data_root.mkdir()
    records = tmp_path / "records.json"
    records.write_text(
        json.dumps([{"ligand_filename": "pocket/ref.sdf", "smiles": "CC"}]),
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"
    repo = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo / "src")

    proc = subprocess.run(
        [
            sys.executable,
            str(repo / "scripts" / "bench_crossdocked.py"),
            "--data-root",
            str(data_root),
            "--input",
            str(records),
            "--output-dir",
            str(output_dir),
            "--max-pockets",
            "1",
            "--samples-per-pocket",
            "1",
            "--dry-run",
            "--trace-llm",
        ],
        cwd=repo,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(proc.stdout)
    summary = Path(payload["output_dir"]) / "summary.json"
    target_dir = Path(payload["output_dir"]) / "pocket"
    result_json = target_dir / "result_0.json"
    result_pkl = target_dir / "result_0.pkl"
    trace = target_dir / "molecule_0.txt"
    llm_trace = target_dir / "llm_trace_0.md"
    assert summary.exists()
    assert result_json.exists()
    assert result_pkl.exists()
    assert trace.exists()
    assert llm_trace.exists()
    saved = json.loads(summary.read_text(encoding="utf-8"))
    assert saved["dry_run"] is True
    assert saved["trace_llm"] is True
    assert saved["num_records"] == 1
    assert saved["results"][0]["llm_trace"] == str(llm_trace)
    assert saved["results"][0]["result_json"] == str(result_json)
    assert saved["results"][0]["ori_score"] == -7.0
    assert saved["results"][0]["chosen_score"] == -7.0
    assert "Scaffold Chosen Molecule part" in trace.read_text(encoding="utf-8")
    assert "InteractionAgent" in llm_trace.read_text(encoding="utf-8")


def test_cli_accepts_cidd_argument_aliases(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    data_root.mkdir()
    records = tmp_path / "records.json"
    records.write_text(
        json.dumps([{"ligand_filename": "pocket/ref.sdf", "smiles": "CC"}]),
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"
    repo = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo / "src")

    proc = subprocess.run(
        [
            sys.executable,
            str(repo / "scripts" / "bench_crossdocked.py"),
            "--data-root",
            str(data_root),
            "--data_path",
            str(records),
            "--output_dir",
            str(output_dir),
            "--max_pockets",
            "1",
            "--samples_per_pocket",
            "1",
            "--dry-run",
        ],
        cwd=repo,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(proc.stdout)
    assert Path(payload["output_dir"], "summary.json").exists()
    assert Path(payload["output_dir"], "pocket", "result_0.json").exists()


def test_cli_cidd_selection_groups_by_pocket(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    data_root.mkdir()
    records = tmp_path / "records.json"
    records.write_text(
        json.dumps(
            [
                {"ligand_filename": "pocket_a/ref.sdf", "smiles": "CC"},
                {"ligand_filename": "pocket_a/ref.sdf", "smiles": "CCC"},
                {"ligand_filename": "pocket_b/ref.sdf", "smiles": "CO"},
                {"ligand_filename": "pocket_b/ref.sdf", "smiles": "CCO"},
            ]
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"
    repo = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo / "src")

    proc = subprocess.run(
        [
            sys.executable,
            str(repo / "scripts" / "bench_crossdocked.py"),
            "--data-root",
            str(data_root),
            "--input",
            str(records),
            "--output-dir",
            str(output_dir),
            "--max-pockets",
            "1",
            "--samples-per-pocket",
            "2",
            "--num-workers",
            "2",
            "--dry-run",
        ],
        cwd=repo,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )

    payload = json.loads(proc.stdout)
    saved = json.loads(Path(payload["output_dir"], "summary.json").read_text(encoding="utf-8"))
    assert saved["selection"]["selection"] == "cidd"
    assert saved["selection"]["input_pockets"] == 2
    assert saved["selection"]["selected_records"] == 2
    assert len(saved["selection"]["selected_pockets"]) == 1
