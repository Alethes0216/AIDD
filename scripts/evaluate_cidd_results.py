#!/usr/bin/env python3
"""Aggregate AIDD CIDD benchmark outputs."""

from __future__ import annotations

import argparse
import collections
import csv
import json
import pickle
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate an AIDD CIDD result directory.")
    parser.add_argument("result_dir", help="Directory containing summary.json or nested result_*.json/result_*.pkl files.")
    parser.add_argument("--output-json", default=None, help="Default: RESULT_DIR/evaluation_summary.json")
    parser.add_argument("--output-csv", default=None, help="Default: RESULT_DIR/evaluation_records.csv")
    parser.add_argument("--meta-log", default=None, help="Default: RESULT_DIR/cidd_meta_log.txt")
    parser.add_argument("--ori-smi", default=None, help="Default: RESULT_DIR/ori_mols.smi")
    parser.add_argument("--gen-smi", default=None, help="Default: RESULT_DIR/gen_mols.smi")
    return parser.parse_args()


def _safe_mean(values: Iterable[Optional[float]]) -> Optional[float]:
    present = [float(value) for value in values if value is not None]
    return mean(present) if present else None


def _mol_metrics(smiles: Optional[str]) -> Dict[str, Optional[float]]:
    if not smiles:
        return {"qed": None, "sa": None, "logp": None, "lipinski": None}
    try:
        from rdkit import Chem
        from rdkit.Chem import Crippen, Descriptors, Lipinski, QED
    except ImportError:
        return {"qed": None, "sa": None, "logp": None, "lipinski": None}

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return {"qed": None, "sa": None, "logp": None, "lipinski": None}
    logp = float(Crippen.MolLogP(mol))
    rule_count = 0
    rule_count += Descriptors.ExactMolWt(mol) < 500
    rule_count += Lipinski.NumHDonors(mol) <= 5
    rule_count += Lipinski.NumHAcceptors(mol) <= 10
    rule_count += -2 <= logp <= 5
    rule_count += Chem.rdMolDescriptors.CalcNumRotatableBonds(mol) <= 10
    sa_score = None
    try:
        from sascorer import compute_sa_score

        sa_score = float(compute_sa_score(mol))
    except Exception:
        pass
    return {
        "qed": float(QED.qed(mol)),
        "sa": sa_score,
        "logp": logp,
        "lipinski": float(rule_count),
    }


def _load_pkl_result(path: Path) -> Dict[str, Any]:
    with path.open("rb") as fh:
        payload = pickle.load(fh)
    if len(payload) < 6:
        raise ValueError(f"Unexpected CIDD result tuple length {len(payload)} in {path}")
    chosen_smi, chosen_report, chosen_score, ori_smi, ori_score, failed_count = payload[:6]
    return {
        "idx": int(path.stem.split("_")[-1]),
        "target": path.parent.name,
        "status": "ok",
        "pipeline_status": "ok",
        "ori_smi": ori_smi,
        "new_smi": chosen_smi,
        "chosen_score": chosen_score,
        "ori_score": ori_score,
        "chosen_retries": failed_count,
        "reason": "",
        "chosen_report": chosen_report,
        "result_pkl": str(path),
    }


def _load_result_items(result_dir: Path) -> tuple[Dict[str, Any], List[Dict[str, Any]]]:
    summary_path = result_dir / "summary.json"
    summary: Dict[str, Any] = {}
    items: List[Dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()

    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        for item in summary.get("results", []):
            copied = dict(item)
            target = copied.get("target") or Path(str(copied.get("ligand_filename", ""))).parent.name
            copied["target"] = str(target)
            key = (str(copied["target"]), int(copied.get("idx", -1)))
            seen.add(key)
            items.append(copied)

    for json_path in sorted(result_dir.glob("*/result_*.json")):
        item = json.loads(json_path.read_text(encoding="utf-8"))
        item.setdefault("target", json_path.parent.name)
        item.setdefault("result_json", str(json_path))
        key = (str(item["target"]), int(item.get("idx", -1)))
        if key not in seen:
            seen.add(key)
            items.append(item)

    for pkl_path in sorted(result_dir.glob("*/result_*.pkl")):
        item = _load_pkl_result(pkl_path)
        key = (str(item["target"]), int(item.get("idx", -1)))
        if key not in seen:
            seen.add(key)
            items.append(item)

    if not summary:
        summary = {
            "dry_run": None,
            "llm": None,
            "num_rounds": None,
            "num_records": len(items),
            "selection": None,
            "results_source": "nested result_*.json/result_*.pkl",
        }
    summary["num_completed_result_files"] = len(items)
    return summary, sorted(items, key=lambda row: (str(row.get("target", "")), int(row.get("idx", -1))))


def _best_candidate(result: Dict[str, Any]) -> tuple[Optional[str], Optional[float]]:
    candidates = result.get("candidates") or []
    scored = [candidate for candidate in candidates if candidate.get("score") is not None]
    if not scored:
        return None, None
    best = min(scored, key=lambda candidate: candidate["score"])
    return best.get("smiles"), best.get("score")


def build_records(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for item in items:
        ori_score = item.get("ori_score")
        chosen_score = item.get("chosen_score")
        best_smi, best_score = _best_candidate(item)
        chosen_smi = item.get("new_smi")
        chosen_delta = chosen_score - ori_score if chosen_score is not None and ori_score is not None else None
        best_delta = best_score - ori_score if best_score is not None and ori_score is not None else None
        chosen_metrics = _mol_metrics(chosen_smi)
        best_metrics = _mol_metrics(best_smi)
        records.append(
            {
                "idx": item.get("idx"),
                "target": item.get("target"),
                "ligand_filename": item.get("ligand_filename"),
                "status": item.get("status"),
                "pipeline_status": item.get("pipeline_status"),
                "ori_smi": item.get("ori_smi"),
                "chosen_smi": chosen_smi,
                "best_candidate_smi": best_smi,
                "ori_score": ori_score,
                "chosen_score": chosen_score,
                "best_candidate_score": best_score,
                "chosen_delta": chosen_delta,
                "best_candidate_delta": best_delta,
                "chosen_improved": chosen_delta is not None and chosen_delta < 0,
                "best_candidate_improved": best_delta is not None and best_delta < 0,
                "num_candidates": item.get("num_candidates", 0),
                "reason": item.get("reason", item.get("error", "")),
                "chosen_qed": chosen_metrics["qed"],
                "chosen_sa": chosen_metrics["sa"],
                "chosen_logp": chosen_metrics["logp"],
                "chosen_lipinski": chosen_metrics["lipinski"],
                "best_qed": best_metrics["qed"],
                "best_sa": best_metrics["sa"],
                "best_logp": best_metrics["logp"],
                "best_lipinski": best_metrics["lipinski"],
                "result_json": item.get("result_json"),
                "result_pkl": item.get("result_pkl"),
            }
        )
    return records


def aggregate(summary: Dict[str, Any], records: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(records)
    status_counts: Dict[str, int] = {}
    for record in records:
        status = str(record.get("status"))
        status_counts[status] = status_counts.get(status, 0) + 1
    ok_records = [record for record in records if record.get("status") == "ok"]
    chosen_scored = [record for record in records if record.get("chosen_score") is not None]
    best_scored = [record for record in records if record.get("best_candidate_score") is not None]
    return {
        "input_summary": {
            "dry_run": summary.get("dry_run"),
            "llm": summary.get("llm"),
            "num_rounds": summary.get("num_rounds"),
            "num_records": summary.get("num_records"),
            "selection": summary.get("selection"),
        },
        "counts": {
            "total": total,
            "status": status_counts,
            "ok": len(ok_records),
            "with_chosen_score": len(chosen_scored),
            "with_any_candidate_score": len(best_scored),
        },
        "rates": {
            "ok_rate": len(ok_records) / total if total else 0,
            "chosen_improvement_rate": (
                sum(1 for record in chosen_scored if record.get("chosen_improved")) / len(chosen_scored)
                if chosen_scored
                else 0
            ),
            "best_candidate_improvement_rate": (
                sum(1 for record in best_scored if record.get("best_candidate_improved")) / len(best_scored)
                if best_scored
                else 0
            ),
        },
        "scores": {
            "mean_ori_score": _safe_mean(record.get("ori_score") for record in records),
            "mean_chosen_score": _safe_mean(record.get("chosen_score") for record in records),
            "mean_best_candidate_score": _safe_mean(record.get("best_candidate_score") for record in records),
            "mean_chosen_delta": _safe_mean(record.get("chosen_delta") for record in records),
            "mean_best_candidate_delta": _safe_mean(record.get("best_candidate_delta") for record in records),
            "mean_num_candidates": _safe_mean(record.get("num_candidates") for record in records),
        },
        "properties": {
            "mean_chosen_qed": _safe_mean(record.get("chosen_qed") for record in records),
            "mean_chosen_sa": _safe_mean(record.get("chosen_sa") for record in records),
            "mean_chosen_logp": _safe_mean(record.get("chosen_logp") for record in records),
            "mean_chosen_lipinski": _safe_mean(record.get("chosen_lipinski") for record in records),
            "mean_best_qed": _safe_mean(record.get("best_qed") for record in records),
            "mean_best_sa": _safe_mean(record.get("best_sa") for record in records),
            "mean_best_logp": _safe_mean(record.get("best_logp") for record in records),
            "mean_best_lipinski": _safe_mean(record.get("best_lipinski") for record in records),
        },
    }


def write_cidd_exports(records: List[Dict[str, Any]], meta_log: Path, ori_smi: Path, gen_smi: Path) -> None:
    by_target: Dict[str, List[Dict[str, Any]]] = collections.defaultdict(list)
    for record in records:
        if record.get("chosen_smi") and record.get("ori_smi"):
            by_target[str(record.get("target") or "")].append(record)

    with meta_log.open("w", encoding="utf-8") as out:
        for target in sorted(by_target):
            out.write(f"============= {target} =============\n")
            for record in sorted(by_target[target], key=lambda row: int(row.get("idx", -1))):
                out.write(
                    f"{target}\tresult_{record.get('idx')}\t{record.get('chosen_score')}\t{record.get('ori_score')}\n"
                )
            out.write("\n")

    with ori_smi.open("w", encoding="utf-8") as fh:
        for target in sorted(by_target):
            for record in sorted(by_target[target], key=lambda row: int(row.get("idx", -1))):
                fh.write(str(record["ori_smi"]) + "\n")

    with gen_smi.open("w", encoding="utf-8") as fh:
        for target in sorted(by_target):
            for record in sorted(by_target[target], key=lambda row: int(row.get("idx", -1))):
                fh.write(str(record["chosen_smi"]) + "\n")


def main() -> int:
    args = parse_args()
    result_dir = Path(args.result_dir)
    summary, items = _load_result_items(result_dir)
    records = build_records(items)
    evaluation = aggregate(summary, records)

    output_json = Path(args.output_json) if args.output_json else result_dir / "evaluation_summary.json"
    output_csv = Path(args.output_csv) if args.output_csv else result_dir / "evaluation_records.csv"
    meta_log = Path(args.meta_log) if args.meta_log else result_dir / "cidd_meta_log.txt"
    ori_smi = Path(args.ori_smi) if args.ori_smi else result_dir / "ori_mols.smi"
    gen_smi = Path(args.gen_smi) if args.gen_smi else result_dir / "gen_mols.smi"
    output_json.write_text(json.dumps(evaluation, indent=2, default=str), encoding="utf-8")
    if records:
        with output_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)
    write_cidd_exports(records, meta_log, ori_smi, gen_smi)
    print(
        json.dumps(
            {
                "evaluation_summary": str(output_json),
                "evaluation_records": str(output_csv),
                "cidd_meta_log": str(meta_log),
                "ori_mols_smi": str(ori_smi),
                "gen_mols_smi": str(gen_smi),
                "num_records": len(records),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
