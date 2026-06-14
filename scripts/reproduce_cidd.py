#!/usr/bin/env python3
"""Small reproduction runner for the local AIDD CIDD data layout."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_ROOT = REPO_ROOT / "data" / "test_set"
DEFAULT_INPUT = (
    REPO_ROOT
    / "data"
    / "sample-20260507T084140Z-3-001"
    / "sample"
    / "decompdiff_vina_docked_pose_checked.pt"
)
DEFAULT_OUTPUT_DIR = REPO_ROOT / "results"


def load_dotenv() -> None:
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run local AIDD CIDD reproduction.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Use mock LLM/docking/PLIP. Default.")
    mode.add_argument("--real", action="store_true", help="Run real LLM/docking/PLIP.")
    parser.add_argument("--data-root", default=None, help=f"Default: {DEFAULT_DATA_ROOT}")
    parser.add_argument("--input", default=None, help=f"Default: {DEFAULT_INPUT}")
    parser.add_argument("--output-dir", default=None, help=f"Default: {DEFAULT_OUTPUT_DIR}")
    parser.add_argument("--max-pockets", type=int, default=None, help="Default: env AIDD_MAX_POCKETS or 10.")
    parser.add_argument("--samples-per-pocket", type=int, default=None, help="Default: env AIDD_SAMPLES_PER_POCKET or 100.")
    parser.add_argument("--num-workers", type=int, default=None, help="Default: env AIDD_NUM_WORKERS or 1.")
    parser.add_argument("--num-rounds", type=int, default=None, help="Default: env AIDD_NUM_ROUNDS or 1.")
    parser.add_argument("--llm", default=None, help="Default: env AIDD_LLM or deepseek-reasoner.")
    parser.add_argument("--seed", type=int, default=2025)
    parser.add_argument("--no-trace", action="store_true", help="Disable llm_trace_*.md output.")
    return parser.parse_args()


def main() -> int:
    load_dotenv()
    args = parse_args()

    data_root = Path(args.data_root or os.getenv("AIDD_DATA_ROOT") or DEFAULT_DATA_ROOT)
    input_file = Path(args.input or os.getenv("AIDD_INPUT") or DEFAULT_INPUT)
    output_dir = Path(args.output_dir or os.getenv("AIDD_OUTPUT_DIR") or DEFAULT_OUTPUT_DIR)
    max_pockets = args.max_pockets or int(os.getenv("AIDD_MAX_POCKETS", "10"))
    samples_per_pocket = args.samples_per_pocket or int(os.getenv("AIDD_SAMPLES_PER_POCKET", "100"))
    num_workers = args.num_workers or int(os.getenv("AIDD_NUM_WORKERS", "1"))
    num_rounds = args.num_rounds or int(os.getenv("AIDD_NUM_ROUNDS", "1"))
    llm = args.llm or os.getenv("AIDD_LLM") or "deepseek-reasoner"

    cmd = [
        sys.executable,
        str(REPO_ROOT / "scripts" / "bench_crossdocked.py"),
        "--data-root",
        str(data_root),
        "--input",
        str(input_file),
        "--output-dir",
        str(output_dir),
        "--max-pockets",
        str(max_pockets),
        "--samples-per-pocket",
        str(samples_per_pocket),
        "--num-workers",
        str(num_workers),
        "--num-rounds",
        str(num_rounds),
        "--seed",
        str(args.seed),
        "--llm",
        llm,
    ]
    if not args.no_trace:
        cmd.append("--trace-llm")
    if not args.real:
        cmd.append("--dry-run")

    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")

    print("mode:", "real" if args.real else "dry-run")
    print("data_root:", data_root)
    print("input:", input_file)
    print("output_dir:", output_dir)
    print("llm:", llm)
    print("selection: cidd")
    print("max_pockets:", max_pockets)
    print("samples_per_pocket:", samples_per_pocket)
    print("num_workers:", num_workers)
    print("num_rounds:", num_rounds)
    print("trace_llm:", not args.no_trace)
    print("command:", " ".join(cmd))

    completed = subprocess.run(cmd, cwd=REPO_ROOT, env=env)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
