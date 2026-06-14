"""Dataset loading helpers for CrossDocked-style CIDD inputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


def flatten_records(records: Any) -> List[Dict[str, Any]]:
    if isinstance(records, dict) and "all_results" in records:
        records = records["all_results"]
    if isinstance(records, list) and records and isinstance(records[0], list):
        records = [item for subset in records for item in subset]
    if not isinstance(records, list):
        raise ValueError("Expected a record list, nested record list, or {'all_results': ...}.")
    output: List[Dict[str, Any]] = []
    for item in records:
        if not isinstance(item, dict):
            raise ValueError(f"Expected dict records, got {type(item).__name__}.")
        output.append(item)
    return output


def load_records(path: str | Path) -> List[Dict[str, Any]]:
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"Input record file does not exist: {source}")
    if source.suffix.lower() == ".json":
        with open(source, "r", encoding="utf-8") as fh:
            return flatten_records(json.load(fh))

    try:
        import torch
    except ImportError as exc:
        raise RuntimeError("Loading non-json CIDD inputs requires torch.") from exc
    return flatten_records(torch.load(source, map_location="cpu"))


def smiles_from_record(record: Dict[str, Any]) -> str:
    smiles = record.get("smiles")
    if smiles:
        return str(smiles)
    mol = record.get("mol")
    if mol is not None:
        try:
            from rdkit import Chem
        except ImportError as exc:
            raise RuntimeError("RDKit is required to derive SMILES from `mol` records.") from exc
        return Chem.MolToSmiles(mol)
    raise ValueError("Record has neither `smiles` nor `mol`.")


def ligand_filename_from_record(record: Dict[str, Any]) -> str:
    ligand_filename = record.get("ligand_filename")
    if not ligand_filename:
        raise ValueError("Record is missing `ligand_filename`.")
    return str(ligand_filename)

