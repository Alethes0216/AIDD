import json
from pathlib import Path
import subprocess
import sys


def test_evaluate_cidd_results_writes_summary_and_csv(tmp_path: Path) -> None:
    result_dir = tmp_path / "run"
    result_dir.mkdir()
    summary = {
        "dry_run": False,
        "llm": "mock",
        "num_rounds": 5,
        "num_records": 2,
        "selection": {"selection": "cidd"},
        "results": [
            {
                "idx": 0,
                "ligand_filename": "pocket/ref.sdf",
                "status": "ok",
                "pipeline_status": "ok",
                "ori_smi": "CC",
                "new_smi": "CCO",
                "ori_score": -7.0,
                "chosen_score": -8.0,
                "num_candidates": 3,
                "candidates": [{"smiles": "CCO", "score": -8.0}],
            },
            {
                "idx": 1,
                "ligand_filename": "pocket/ref.sdf",
                "status": "too_few_candidates",
                "pipeline_status": "too_few_candidates",
                "ori_smi": "CCC",
                "ori_score": -6.0,
                "num_candidates": 1,
                "candidates": [{"smiles": "CCCC", "score": -6.5}],
            },
        ],
    }
    (result_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    repo = Path(__file__).resolve().parents[1]

    subprocess.run(
        [sys.executable, str(repo / "scripts" / "evaluate_cidd_results.py"), str(result_dir)],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    )

    evaluation = json.loads((result_dir / "evaluation_summary.json").read_text(encoding="utf-8"))
    assert evaluation["counts"]["total"] == 2
    assert evaluation["counts"]["ok"] == 1
    assert evaluation["rates"]["chosen_improvement_rate"] == 1.0
    assert evaluation["rates"]["best_candidate_improvement_rate"] == 1.0
    assert (result_dir / "evaluation_records.csv").exists()
