#!/usr/bin/env python3
"""Build a paper-style metric table for AIDD CIDD result directories.

This script ports the locally computable CIDD evaluation pieces:
- RDKit QED, LogP, Lipinski, molecular weight
- CIDD normalized SA score
- CIDD ring reasonability ratio (reported here as MRR/reasonable_rate)
- A lightweight success proxy using Vina/QED/SA thresholds

QikProp pass ratio requires external Schrödinger QikProp/LigPrep outputs. If
those CSVs are provided, this script can parse them; it does not run QikProp.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any, Dict, Iterable, List, Optional


PAPER_CIDD_ROW = {
    "method": "Paper CIDD",
    "n": None,
    "vina": -8.496,
    "qed": 0.576,
    "sa": 0.735,
    "mrr": 0.8174,
    "success": 0.3459,
    "qikprop": 0.3522,
    "mw": 336.70,
    "notes": "CrossDocked2020 full test; paper Table 1",
}

SUCCESS_VINA_THRESHOLD = -8.18
SUCCESS_QED_THRESHOLD = 0.25
SUCCESS_SA_THRESHOLD = 0.59

QIKPROP_REGION = {
    "SASA": (300.0, 1000.0),
    "FOSA": (0.0, 750.0),
    "FISA": (7.0, 330.0),
    "IP(eV)": (7.9, 10.5),
    "EA(eV)": (-0.9, 1.7),
    "#metab": (1.0, 8.0),
    "PercentHumanOralAbsorption": (25.0, 100.0),
    "PSA": (7.0, 200.0),
    "RuleOfFive": (0.0, 3.0),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a paper-style CIDD metric table.")
    parser.add_argument("result_dir", help="AIDD result directory containing evaluation_records.csv.")
    parser.add_argument("--output-dir", default=None, help="Default: RESULT_DIR/analysis")
    parser.add_argument("--qikprop-ori-csv", default=None, help="Optional original QikProp CSV.")
    parser.add_argument("--qikprop-gen-csv", default=None, help="Optional generated/chosen QikProp CSV.")
    return parser.parse_args()


def _load_rdkit():
    try:
        from rdkit import Chem
        from rdkit.Chem import Crippen, Descriptors, Lipinski, QED
    except ImportError as exc:
        raise SystemExit(
            "RDKit is required. Use /AIRvePFS/dair/conda_envs/biomed_ygb/bin/python "
            "to run this script."
        ) from exc
    return Chem, Crippen, Descriptors, Lipinski, QED


def _load_sascorer() -> Any:
    candidates: List[Path] = []
    try:
        import rdkit

        candidates.append(Path(rdkit.__file__).resolve().parent / "Contrib" / "SA_Score")
    except Exception:
        pass
    candidates.append(Path(__file__).resolve().parents[2] / "CIDD" / "src" / "evaluation")

    for path in candidates:
        if (path / "sascorer.py").exists():
            sys.path.insert(0, str(path))
            try:
                import sascorer  # type: ignore

                return sascorer
            except Exception:
                sys.path.pop(0)
    raise SystemExit("Could not import sascorer from RDKit Contrib or ../CIDD/src/evaluation.")


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "None", "nan"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_mean(values: Iterable[Optional[float]]) -> Optional[float]:
    present = [float(v) for v in values if v is not None]
    return mean(present) if present else None


def get_co_id(mol: Any) -> set[int]:
    co_ids: set[int] = set()
    Chem, *_ = _load_rdkit()
    for bond in mol.GetBonds():
        if bond.GetBondType() != Chem.rdchem.BondType.DOUBLE:
            continue
        atom1 = bond.GetBeginAtom()
        atom2 = bond.GetEndAtom()
        if atom1.GetSymbol() == "C" and atom2.GetSymbol() in {"N", "O"}:
            co_ids.add(atom1.GetIdx())
        elif atom2.GetSymbol() == "C" and atom1.GetSymbol() in {"N", "O"}:
            co_ids.add(atom2.GetIdx())
    return co_ids


def get_ring_groups(mol: Any) -> Dict[int, tuple]:
    ring_atoms = mol.GetRingInfo().AtomRings()
    groups: Dict[int, tuple] = defaultdict(tuple)
    assigned = [-1] * len(ring_atoms)

    def merge_groups(ring_idx: int, group_idx: int) -> None:
        stack = [ring_idx]
        groups[group_idx] = (ring_atoms[ring_idx],)
        assigned[ring_idx] = group_idx
        while stack:
            current_idx = stack.pop()
            current = set(ring_atoms[current_idx])
            for idx, other in enumerate(ring_atoms):
                if assigned[idx] != -1:
                    continue
                if not current.isdisjoint(other):
                    assigned[idx] = group_idx
                    groups[group_idx] += (other,)
                    stack.append(idx)

    group_idx = 0
    for ring_idx in range(len(ring_atoms)):
        if assigned[ring_idx] == -1:
            merge_groups(ring_idx, group_idx)
            group_idx += 1
    return groups


def check_reasonable(mol: Any, smiles: str) -> tuple[Optional[bool], Optional[float]]:
    if mol is None:
        return None, None
    Chem, *_ = _load_rdkit()
    groups = get_ring_groups(mol)
    co_ids = get_co_id(mol)
    reasonable = True
    unreasonable_atom_ratio = 0.0
    ring_atoms = {idx for group in groups.values() for ring in group for idx in ring}
    ring_atom_num = len(ring_atoms)

    if any(len(group) > 1 for group in groups.values()):
        no_sp2 = True
        unreasonable_atom_count = 0
        for group in groups.values():
            if len(group) <= 1:
                continue
            for ring in group:
                for atom_idx in ring:
                    atom = mol.GetAtomWithIdx(atom_idx)
                    if atom.GetSymbol() == "C" and atom.GetHybridization() == Chem.rdchem.HybridizationType.SP2:
                        no_sp2 = False
                        break
                if not no_sp2:
                    break
            unreasonable_atom_count += sum(len(ring) for ring in group)
        if no_sp2 and unreasonable_atom_count > 0:
            ratio = unreasonable_atom_count / ring_atom_num if ring_atom_num else 0.0
            return False, ratio

    for group in groups.values():
        verified_sp2: set[int] = set()
        verified_non_sp2: set[int] = set()
        remaining_rings = []
        for ring in group:
            sp2_atoms = []
            non_sp2_atoms = []
            for atom_idx in ring:
                atom = mol.GetAtomWithIdx(atom_idx)
                if atom.GetSymbol() == "C" and atom_idx not in co_ids:
                    if atom.GetHybridization() == Chem.rdchem.HybridizationType.SP2:
                        sp2_atoms.append(atom_idx)
                    else:
                        non_sp2_atoms.append(atom_idx)
            if len(sp2_atoms) == len(ring):
                verified_sp2.update(ring)
            elif len(non_sp2_atoms) == len(ring):
                verified_non_sp2.update(ring)
            else:
                remaining_rings.append(ring)

        while remaining_rings:
            new_sp2: set[int] = set()
            new_non_sp2: set[int] = set()
            for ring in remaining_rings[:]:
                remaining = set(ring) - verified_sp2 - verified_non_sp2
                is_sp2 = all(
                    mol.GetAtomWithIdx(idx).GetHybridization() == Chem.rdchem.HybridizationType.SP2
                    for idx in remaining
                    if mol.GetAtomWithIdx(idx).GetSymbol() == "C" and idx not in co_ids
                )
                is_non_sp2 = all(
                    mol.GetAtomWithIdx(idx).GetHybridization() != Chem.rdchem.HybridizationType.SP2
                    for idx in remaining
                    if mol.GetAtomWithIdx(idx).GetSymbol() == "C" and idx not in co_ids
                )
                if is_sp2:
                    new_sp2.update(remaining)
                    remaining_rings.remove(ring)
                elif is_non_sp2:
                    new_non_sp2.update(remaining)
                    remaining_rings.remove(ring)
            verified_sp2.update(new_sp2)
            verified_non_sp2.update(new_non_sp2)
            if not new_sp2 and not new_non_sp2:
                break

        if remaining_rings:
            count = sum(len(ring) for ring in remaining_rings)
            unreasonable_atom_ratio = count / ring_atom_num if ring_atom_num else 0.0
            reasonable = False
            break

    return reasonable, unreasonable_atom_ratio


def calc_mol_metrics(smiles: str, vina_score: Optional[float]) -> Dict[str, Any]:
    Chem, Crippen, Descriptors, Lipinski, QED = _load_rdkit()
    sascorer = _load_sascorer()
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if mol is None:
        return {
            "valid": False,
            "vina": vina_score,
            "qed": None,
            "sa": None,
            "sa_raw": None,
            "logp": None,
            "lipinski": None,
            "mw": None,
            "reasonable": None,
            "unreasonable_atom_ratio": None,
            "success": None,
        }

    raw_sa = float(sascorer.calculateScore(mol))
    sa_norm = round((10.0 - raw_sa) / 9.0, 2)
    logp = float(Crippen.MolLogP(mol))
    mw = float(Descriptors.ExactMolWt(mol))
    lipinski = int(
        sum(
            [
                mw < 500,
                Lipinski.NumHDonors(mol) <= 5,
                Lipinski.NumHAcceptors(mol) <= 10,
                -2 <= logp <= 5,
                Chem.rdMolDescriptors.CalcNumRotatableBonds(mol) <= 10,
            ]
        )
    )
    reasonable, unreasonable_ratio = check_reasonable(mol, smiles)
    success = (
        vina_score is not None
        and vina_score < SUCCESS_VINA_THRESHOLD
        and float(QED.qed(mol)) > SUCCESS_QED_THRESHOLD
        and sa_norm > SUCCESS_SA_THRESHOLD
    )
    return {
        "valid": True,
        "vina": vina_score,
        "qed": float(QED.qed(mol)),
        "sa": sa_norm,
        "sa_raw": raw_sa,
        "logp": logp,
        "lipinski": lipinski,
        "mw": mw,
        "reasonable": reasonable,
        "unreasonable_atom_ratio": unreasonable_ratio,
        "success": bool(success),
    }


def prefixed(metrics: Dict[str, Any], prefix: str) -> Dict[str, Any]:
    return {f"{prefix}_{key}": value for key, value in metrics.items()}


def load_records(result_dir: Path) -> List[Dict[str, str]]:
    records_path = result_dir / "evaluation_records.csv"
    if not records_path.exists():
        raise SystemExit(f"Missing {records_path}. Run scripts/evaluate_cidd_results.py first.")
    with records_path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def build_metric_records(records: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    metric_records: List[Dict[str, Any]] = []
    for row in records:
        ori = calc_mol_metrics(row.get("ori_smi", ""), _safe_float(row.get("ori_score")))
        chosen = calc_mol_metrics(row.get("chosen_smi", ""), _safe_float(row.get("chosen_score")))
        best = calc_mol_metrics(row.get("best_candidate_smi", ""), _safe_float(row.get("best_candidate_score")))
        metric_records.append(
            {
                "idx": row.get("idx"),
                "target": row.get("target"),
                "chosen_delta": _safe_float(row.get("chosen_delta")),
                "best_candidate_delta": _safe_float(row.get("best_candidate_delta")),
                "chosen_is_best": _safe_float(row.get("chosen_score")) == _safe_float(row.get("best_candidate_score")),
                **prefixed(ori, "ori"),
                **prefixed(chosen, "chosen"),
                **prefixed(best, "best"),
                "chosen_smi": row.get("chosen_smi"),
                "best_candidate_smi": row.get("best_candidate_smi"),
                "ori_smi": row.get("ori_smi"),
            }
        )
    return metric_records


def summarize(metric_records: List[Dict[str, Any]], prefix: str, qikprop: Optional[float] = None) -> Dict[str, Any]:
    return {
        "method": f"AIDD CIDD {prefix}",
        "n": len(metric_records),
        "vina": _safe_mean(row.get(f"{prefix}_vina") for row in metric_records),
        "qed": _safe_mean(row.get(f"{prefix}_qed") for row in metric_records),
        "sa": _safe_mean(row.get(f"{prefix}_sa") for row in metric_records),
        "sa_raw": _safe_mean(row.get(f"{prefix}_sa_raw") for row in metric_records),
        "mrr": _safe_mean(1.0 if row.get(f"{prefix}_reasonable") else 0.0 for row in metric_records),
        "success": _safe_mean(1.0 if row.get(f"{prefix}_success") else 0.0 for row in metric_records),
        "qikprop": qikprop,
        "mw": _safe_mean(row.get(f"{prefix}_mw") for row in metric_records),
        "logp": _safe_mean(row.get(f"{prefix}_logp") for row in metric_records),
        "lipinski": _safe_mean(row.get(f"{prefix}_lipinski") for row in metric_records),
        "notes": "Small AIDD reproduction subset; not full CrossDocked2020",
    }


def normalize_qikprop_columns(row: Dict[str, str]) -> Dict[str, str]:
    normalized = dict(row)
    if "QPlogPo/w" in normalized and "QPlogPo_w" not in normalized:
        normalized["QPlogPo_w"] = normalized["QPlogPo/w"]
    if "ACxDN^.5/SA" in normalized and "ACxDN^.5_SA" not in normalized:
        normalized["ACxDN^.5_SA"] = normalized["ACxDN^.5/SA"]
    return normalized


def qikprop_pass_ratio(path: Optional[Path]) -> Optional[float]:
    if path is None:
        return None
    if not path.exists():
        raise SystemExit(f"QikProp CSV not found: {path}")
    with path.open(newline="", encoding="utf-8") as fh:
        rows = [normalize_qikprop_columns(row) for row in csv.DictReader(fh)]
    if not rows:
        return None

    molecule_column = "molecule" if "molecule" in rows[0] else None
    grouped: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    if molecule_column:
        for row in rows:
            grouped[row.get(molecule_column, "")].append(row)
    else:
        for idx, row in enumerate(rows):
            grouped[str(idx)].append(row)

    passed = 0
    for group in grouped.values():
        group_passed = False
        for row in group:
            checks = []
            for prop, (low, high) in QIKPROP_REGION.items():
                value = _safe_float(row.get(prop))
                if value is not None:
                    checks.append(low <= value <= high)
            if checks and all(checks):
                group_passed = True
                break
        passed += int(group_passed)
    return passed / len(grouped) if grouped else None


def format_float(value: Any, percent: bool = False) -> str:
    if value is None:
        return "NA"
    if percent:
        return f"{100.0 * float(value):.2f}%"
    return f"{float(value):.4f}"


def markdown_table(rows: List[Dict[str, Any]]) -> str:
    headers = ["Method", "N", "Vina", "QED", "SA", "MRR", "Success", "QikProp", "MW", "Notes"]
    lines = [
        "| " + " | ".join(headers) + " |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(row["method"]),
                    "NA" if row.get("n") is None else str(row["n"]),
                    format_float(row.get("vina")),
                    format_float(row.get("qed")),
                    format_float(row.get("sa")),
                    format_float(row.get("mrr"), percent=True),
                    format_float(row.get("success"), percent=True),
                    format_float(row.get("qikprop"), percent=True),
                    format_float(row.get("mw")),
                    str(row.get("notes", "")),
                ]
            )
            + " |"
        )
    return "\n".join(lines) + "\n"


def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    result_dir = Path(args.result_dir)
    output_dir = Path(args.output_dir) if args.output_dir else result_dir / "analysis"
    output_dir.mkdir(parents=True, exist_ok=True)

    records = load_records(result_dir)
    metric_records = build_metric_records(records)
    qikprop_ori = qikprop_pass_ratio(Path(args.qikprop_ori_csv)) if args.qikprop_ori_csv else None
    qikprop_gen = qikprop_pass_ratio(Path(args.qikprop_gen_csv)) if args.qikprop_gen_csv else None

    summary_rows = [
        PAPER_CIDD_ROW,
        summarize(metric_records, "ori", qikprop_ori),
        summarize(metric_records, "chosen", qikprop_gen),
        summarize(metric_records, "best", qikprop_gen),
    ]
    payload = {
        "result_dir": str(result_dir),
        "metric_definitions": {
            "vina": "Mean docking score; lower is better.",
            "sa": "CIDD normalized SA score, round((10 - raw_sa) / 9, 2); higher is better.",
            "mrr": "Ring reasonability rate from CIDD check_reasonable logic.",
            "success": (
                f"Proxy success: vina < {SUCCESS_VINA_THRESHOLD}, "
                f"QED > {SUCCESS_QED_THRESHOLD}, SA > {SUCCESS_SA_THRESHOLD}."
            ),
            "qikprop": "Parsed from optional QikProp CSV; unavailable if CSVs are absent.",
        },
        "environment_notes": {
            "rdkit_required": True,
            "qikprop_requires_schrodinger": True,
            "schrodinger_checked_path": "/opt/schrodinger2021-2",
        },
        "summary_rows": summary_rows,
        "chosen_not_best_count": sum(1 for row in metric_records if not row.get("chosen_is_best")),
    }

    write_csv(output_dir / "paper_metrics_records.csv", metric_records)
    write_csv(output_dir / "paper_metrics_summary.csv", summary_rows)
    (output_dir / "paper_metrics_summary.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (output_dir / "paper_metrics_table.md").write_text(markdown_table(summary_rows), encoding="utf-8")

    print(
        json.dumps(
            {
                "output_dir": str(output_dir),
                "paper_metrics_table": str(output_dir / "paper_metrics_table.md"),
                "paper_metrics_summary": str(output_dir / "paper_metrics_summary.json"),
                "paper_metrics_records": str(output_dir / "paper_metrics_records.csv"),
                "num_records": len(metric_records),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
