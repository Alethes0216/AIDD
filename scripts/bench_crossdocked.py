#!/usr/bin/env python3
"""Benchmark entry point for CIDD on CrossDocked-style inputs."""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
from pathlib import Path
import random
import subprocess
import sys
import time
from typing import Any, Dict, List

from aidd.config import AIDDConfig, CIDDConfig
from aidd.io.dataset import ligand_filename_from_record, load_records, smiles_from_record


REPO_ROOT = Path(__file__).resolve().parents[1]


def load_env_file() -> None:
    """Load repo-local .env when python-dotenv is installed."""

    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(REPO_ROOT / ".env")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the AIDD CIDD CrossDocked benchmark.")
    parser.add_argument("--data-root", default=None, help="CrossDocked data root. Defaults to AIDD_DATA_ROOT or CIDD_DATA_ROOT.")
    parser.add_argument("--input", "--data-path", "--data_path", dest="input", default=None, help="Input .pt or .json record file.")
    parser.add_argument("--output-dir", "--output_dir", dest="output_dir", default=None, help="Output directory. Defaults to AIDD_OUTPUT_DIR or ./results.")
    parser.add_argument("--max-pockets", "--max_pockets", dest="max_pockets", type=int, default=None, help="Number of shuffled pockets to keep. Defaults to AIDD_MAX_POCKETS/CIDD_MAX_POCKETS or 10.")
    parser.add_argument("--samples-per-pocket", "--samples_per_pocket", dest="samples_per_pocket", type=int, default=None, help="Random molecules per pocket. Defaults to AIDD_SAMPLES_PER_POCKET/CIDD_SAMPLES_PER_POCKET or 100.")
    parser.add_argument("--num-workers", "--num_workers", dest="num_workers", type=int, default=1, help="Number of task_script worker processes.")
    parser.add_argument("--seed", type=int, default=2025)
    parser.add_argument("--llm", default=None, help="LLM identifier. Defaults to AIDD_LLM/CIDD_LLM or deepseek-reasoner.")
    parser.add_argument("--num-rounds", "--num_rounds", dest="num_rounds", type=int, default=None, help="Number of CIDD design rounds. Defaults to 5.")
    parser.add_argument("--trace-llm", "--trace_llm", dest="trace_llm", action="store_true", help="Write per-sample markdown traces for every LLM call.")
    parser.add_argument("--dry-run", action="store_true", help="Use mock pipeline; do not call LLM, docking, PLIP, or data constructors.")
    args = parser.parse_args()
    if args.input is None:
        parser.error("--input or CIDD-compatible --data_path is required.")
    return args


def _select_records(records: List[Dict[str, Any]], args: argparse.Namespace) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    rng = random.Random(args.seed)
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for record in records:
        ligand_filename = ligand_filename_from_record(record)
        groups.setdefault(ligand_filename, []).append(record)

    pocket_keys = list(groups)
    rng.shuffle(pocket_keys)
    max_pockets = args.max_pockets
    if max_pockets is None:
        max_pockets = int(os.getenv("AIDD_MAX_POCKETS") or os.getenv("CIDD_MAX_POCKETS") or 10)
    samples_per_pocket = args.samples_per_pocket
    if samples_per_pocket is None:
        samples_per_pocket = int(os.getenv("AIDD_SAMPLES_PER_POCKET") or os.getenv("CIDD_SAMPLES_PER_POCKET") or 100)

    selected: List[Dict[str, Any]] = []
    selected_pockets: List[Dict[str, Any]] = []
    for ligand_filename in pocket_keys[:max_pockets]:
        group = groups[ligand_filename]
        count = min(samples_per_pocket, len(group))
        sampled = rng.sample(group, count)
        selected.extend(sampled)
        selected_pockets.append(
            {
                "ligand_filename": ligand_filename,
                "available_records": len(group),
                "selected_records": count,
            }
        )

    return selected, {
        "selection": "cidd",
        "input_records": len(records),
        "input_pockets": len(groups),
        "selected_records": len(selected),
        "selected_pockets": selected_pockets,
        "max_pockets": max_pockets,
        "samples_per_pocket": samples_per_pocket,
        "seed": args.seed,
    }


def _task_output_dir(run_dir: Path, ligand_filename: str) -> Path:
    return run_dir / Path(ligand_filename).parent


def _run_task(task: Dict[str, Any]) -> Dict[str, Any]:
    started = time.time()
    target = str(Path(task["ligand_filename"]).parent)
    print(
        f"[task-start] idx={task['idx']} target={target} pid={os.getpid()}",
        file=sys.stderr,
        flush=True,
    )
    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts" / "task_script_crossdocked.py"),
        task["ligand_filename"],
        task["smiles"],
        str(task["idx"]),
        str(task["run_dir"]),
        "--data-root",
        str(task["data_root"]),
        "--llm",
        task["llm"],
        "--num-rounds",
        str(task["num_rounds"]),
        "--seed",
        str(task["seed"]),
    ]
    if task["trace_llm"]:
        cmd.append("--trace-llm")
    if task["dry_run"]:
        cmd.append("--dry-run")

    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    process = subprocess.Popen(
        cmd,
        cwd=REPO_ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=1,
    )
    stderr_lines: List[str] = []
    if process.stderr is not None:
        for line in process.stderr:
            stderr_lines.append(line)
            print(f"[task {task['idx']} stderr] {line}", end="", file=sys.stderr, flush=True)
    stdout_text = process.stdout.read() if process.stdout is not None else ""
    returncode = process.wait()
    stderr_text = "".join(stderr_lines)
    elapsed = time.time() - started
    target_dir = _task_output_dir(Path(task["run_dir"]), task["ligand_filename"])
    result_json = target_dir / f"result_{task['idx']}.json"
    if result_json.exists():
        summary = json.loads(result_json.read_text(encoding="utf-8"))
    else:
        summary = {
            "idx": task["idx"],
            "ligand_filename": task["ligand_filename"],
            "ori_smi": task["smiles"],
            "target": target,
            "status": "error",
            "error": stderr_text.strip() or stdout_text.strip() or f"task exited {returncode}",
        }
    summary["task_returncode"] = returncode
    summary["task_elapsed_sec"] = round(elapsed, 3)
    if stderr_text.strip():
        summary["task_stderr"] = stderr_text.strip()
    return summary


def _format_elapsed(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h{minutes:02d}m{sec:02d}s"
    if minutes:
        return f"{minutes}m{sec:02d}s"
    return f"{sec}s"


def _print_progress(summary: Dict[str, Any], completed: int, total: int, started: float) -> None:
    elapsed = time.time() - started
    per_task = float(summary.get("task_elapsed_sec") or 0)
    status = summary.get("status")
    idx = summary.get("idx")
    target = summary.get("target") or Path(str(summary.get("ligand_filename", ""))).parent
    print(
        (
            f"[{completed}/{total}] idx={idx} target={target} status={status} "
            f"case_time={_format_elapsed(per_task)} total_time={_format_elapsed(elapsed)}"
        ),
        file=sys.stderr,
        flush=True,
    )


def _run_tasks_with_progress(tasks: List[Dict[str, Any]], num_workers: int) -> List[Dict[str, Any]]:
    total = len(tasks)
    started = time.time()
    summaries: List[Dict[str, Any]] = []
    print(
        f"[benchmark] starting {total} molecule tasks with num_workers={num_workers}",
        file=sys.stderr,
        flush=True,
    )

    try:
        from tqdm import tqdm
    except ImportError:
        tqdm = None

    if num_workers <= 1 or total <= 1:
        iterator = (_run_task(task) for task in tasks)
        progress_iter = tqdm(iterator, total=total, file=sys.stderr, desc="molecules") if tqdm else iterator
        for completed, summary in enumerate(progress_iter, start=1):
            summaries.append(summary)
            _print_progress(summary, completed, total, started)
    else:
        with mp.Pool(num_workers) as pool:
            iterator = pool.imap_unordered(_run_task, tasks)
            progress_iter = tqdm(iterator, total=total, file=sys.stderr, desc="molecules") if tqdm else iterator
            for completed, summary in enumerate(progress_iter, start=1):
                summaries.append(summary)
                _print_progress(summary, completed, total, started)

    summaries.sort(key=lambda item: int(item.get("idx", 0)))
    print(
        f"[benchmark] finished {len(summaries)}/{total} tasks in {_format_elapsed(time.time() - started)}",
        file=sys.stderr,
        flush=True,
    )
    return summaries


def main() -> int:
    load_env_file()
    args = parse_args()
    config = AIDDConfig.from_env(args.data_root, args.output_dir, seed=args.seed)
    if config.data_root is None:
        raise SystemExit("--data-root or AIDD_DATA_ROOT/CIDD_DATA_ROOT is required.")
    if not config.data_root.exists():
        raise SystemExit(f"Data root does not exist: {config.data_root}")

    records = load_records(args.input)
    records, selection_metadata = _select_records(records, args)

    random.seed(args.seed)
    output_dir = config.output_dir / time.strftime("%Y%m%d-%H%M%S")
    output_dir.mkdir(parents=True, exist_ok=True)
    cidd_config = CIDDConfig(
        llm=args.llm or os.getenv("AIDD_LLM") or os.getenv("CIDD_LLM") or "deepseek-reasoner",
        num_rounds=args.num_rounds or int(os.getenv("AIDD_NUM_ROUNDS") or os.getenv("CIDD_NUM_ROUNDS") or 5),
        seed=args.seed,
    )
    tasks = [
        {
            "idx": idx,
            "ligand_filename": ligand_filename_from_record(record),
            "smiles": smiles_from_record(record),
            "run_dir": str(output_dir),
            "data_root": str(config.data_root),
            "llm": cidd_config.llm,
            "num_rounds": cidd_config.num_rounds,
            "seed": args.seed,
            "trace_llm": args.trace_llm,
            "dry_run": args.dry_run,
        }
        for idx, record in enumerate(records)
    ]

    summaries = _run_tasks_with_progress(tasks, args.num_workers)

    aggregate = {
        "dry_run": args.dry_run,
        "llm": cidd_config.llm,
        "num_rounds": cidd_config.num_rounds,
        "num_workers": args.num_workers,
        "trace_llm": args.trace_llm,
        "num_records": len(records),
        "selection": selection_metadata,
        "results": summaries,
    }
    with open(output_dir / "summary.json", "w", encoding="utf-8") as fh:
        json.dump(aggregate, fh, indent=2, default=str)
    print(json.dumps({"output_dir": str(output_dir), "num_records": len(records), "dry_run": args.dry_run}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
