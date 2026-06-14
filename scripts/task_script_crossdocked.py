#!/usr/bin/env python3
"""Run one AIDD CIDD CrossDocked task.

This mirrors CIDD's task_script_smiles_crossdocked.py: the benchmark driver
selects molecules and this script owns one molecule's generation outputs.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from aidd.cidd.benchmark_io import run_one_record
from aidd.config import CIDDConfig


REPO_ROOT = Path(__file__).resolve().parents[1]


def load_env_file() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(REPO_ROOT / ".env")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one AIDD CIDD CrossDocked molecule task.")
    parser.add_argument("ligand_filename")
    parser.add_argument("smiles")
    parser.add_argument("idx", type=int)
    parser.add_argument("run_dir")
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--llm", default=None)
    parser.add_argument("--num-rounds", type=int, default=None)
    parser.add_argument("--seed", type=int, default=2025)
    parser.add_argument("--trace-llm", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> int:
    load_env_file()
    args = parse_args()
    target = str(Path(args.ligand_filename).parent)
    output_dir = Path(args.run_dir) / target
    print(
        f"[task-script-start] idx={args.idx} target={target} llm={args.llm or os.getenv('AIDD_LLM') or os.getenv('CIDD_LLM') or 'deepseek-reasoner'}",
        file=sys.stderr,
        flush=True,
    )
    config = CIDDConfig(
        llm=args.llm or os.getenv("AIDD_LLM") or os.getenv("CIDD_LLM") or "deepseek-reasoner",
        num_rounds=args.num_rounds or int(os.getenv("AIDD_NUM_ROUNDS") or os.getenv("CIDD_NUM_ROUNDS") or 5),
        seed=args.seed,
    )
    summary = run_one_record(
        data_root=Path(args.data_root),
        output_dir=output_dir,
        ligand_filename=args.ligand_filename,
        smiles=args.smiles,
        idx=args.idx,
        config=config,
        dry_run=args.dry_run,
        trace_llm=args.trace_llm,
    )
    print(
        f"[task-script-finish] idx={args.idx} target={target} status={summary.get('status')}",
        file=sys.stderr,
        flush=True,
    )
    print(json.dumps(summary, default=str))
    return 0 if summary.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
