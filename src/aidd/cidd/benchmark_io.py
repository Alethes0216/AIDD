"""Shared helpers for CIDD-style benchmark execution."""

from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import Any, Dict

from aidd.adapters import openbiomed as obm
from aidd.cidd.pipeline import CIDDGenerationPipeline
from aidd.cidd.results import write_cidd_trace
from aidd.cidd.tracing import MarkdownLLMTraceLogger
from aidd.config import CIDDConfig
from aidd.llm.client import MockLLMClient
from aidd.metrics.docking import MockDockingBackend, MockInteractionAnalyzer


class DryRunMolecule:
    def __init__(self, smiles: str) -> None:
        self.smiles = smiles
        self.conformer = None


class DryRunPocket:
    orig_protein = None


def make_dry_pipeline(seed: int) -> CIDDGenerationPipeline:
    mock_llm = MockLLMClient()
    return CIDDGenerationPipeline(
        config=CIDDConfig(num_rounds=3, choose_min_candidates=1, seed=seed),
        llm_client=mock_llm,
        molgen_llm_client=mock_llm,
        docking_backend=MockDockingBackend(score=-7.0),
        interaction_analyzer=MockInteractionAnalyzer(),
        molecule_factory=DryRunMolecule,
        fragment_table=lambda molecule: "0 C 0.0 0.0 0.0 C\n",
    )


def make_real_inputs(data_root: Path, ligand_filename: str, smiles: str) -> tuple[Any, Any]:
    ligand_path = data_root / ligand_filename
    pocket_dir = Path(ligand_filename).parent
    protein_path = data_root / pocket_dir / (Path(ligand_filename).name[:10] + ".pdb")
    if not protein_path.exists():
        candidates = sorted((data_root / pocket_dir).glob("*.pdb"))
        if not candidates:
            raise FileNotFoundError(f"No PDB file found under {data_root / pocket_dir}")
        protein_path = candidates[0]
    protein = obm.protein_from_pdb(protein_path)
    ref_ligand = obm.molecule_from_sdf(ligand_path)
    pocket = obm.pocket_from_protein_ref_ligand(protein, ref_ligand)
    obm.set_ref_ligand(pocket, ref_ligand)
    return obm.molecule_from_smiles(smiles), pocket


def result_to_dict(record: Dict[str, Any], status: str, result: Any = None, error: str = "") -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "ligand_filename": record.get("ligand_filename"),
        "ori_smi": record.get("smiles"),
        "status": status,
    }
    if error:
        payload["error"] = error
    if result is not None:
        payload["new_smi"] = result.chosen.smiles if result.chosen else None
        payload["chosen_score"] = result.chosen.score if result.chosen else None
        payload["chosen_retries"] = result.chosen.retries if result.chosen else None
        payload["reason"] = result.reason
        payload["num_candidates"] = len(result.candidates)
        payload["pipeline_status"] = result.status
        if result.original_report is not None:
            payload["ori_score"] = result.original_report.score
            payload["ori_report"] = result.original_report.report
            payload["ori_interaction_text"] = result.original_report.interaction_text
        payload["candidates"] = [
            {
                "smiles": candidate.smiles,
                "score": candidate.score,
                "report": candidate.report,
                "interaction_text": candidate.interaction_text,
                "fragment_match": candidate.fragment_match,
                "design": candidate.design,
                "reflection": candidate.reflection,
                "retries": candidate.retries,
                "docked_molecule": type(candidate.docked_molecule).__name__,
            }
            for candidate in result.candidates
        ]
    return payload


def write_cidd_result_pickle(result: Any, output_path: str | Path) -> None:
    """Write a CIDD-compatible result tuple.

    CIDD's evaluation scripts expect a six-item tuple. The original task
    script sometimes writes two molecule objects as extra fields; those are
    not portable across environments, so AIDD writes the stable six fields.
    """

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    chosen = result.chosen
    original = result.original_report
    payload = (
        chosen.smiles if chosen else None,
        chosen.report if chosen else None,
        chosen.score if chosen else None,
        result.original_smiles,
        original.score if original else None,
        chosen.retries if chosen else None,
    )
    with output.open("wb") as fh:
        pickle.dump(payload, fh)


def run_one_record(
    *,
    data_root: Path,
    output_dir: Path,
    ligand_filename: str,
    smiles: str,
    idx: int,
    config: CIDDConfig,
    dry_run: bool,
    trace_llm: bool,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    pipeline = make_dry_pipeline(config.seed) if dry_run else CIDDGenerationPipeline(config=config)
    try:
        if dry_run:
            molecule, pocket = DryRunMolecule(smiles), DryRunPocket()
        else:
            molecule, pocket = make_real_inputs(data_root, ligand_filename, smiles)
        llm_trace_path = output_dir / f"llm_trace_{idx}.md"
        if trace_llm:
            pipeline.set_trace_logger(
                MarkdownLLMTraceLogger(
                    llm_trace_path,
                    sample_idx=idx,
                    ligand_filename=ligand_filename,
                )
            )
        result = pipeline.run(molecule, pocket)
        summary = result_to_dict({"ligand_filename": ligand_filename, "smiles": smiles}, result.status, result=result)
        if trace_llm:
            summary["llm_trace"] = str(llm_trace_path)
        write_cidd_trace(result, output_dir / f"molecule_{idx}.txt")
        if result.chosen is not None and result.original_report is not None:
            write_cidd_result_pickle(result, output_dir / f"result_{idx}.pkl")
    except (RuntimeError, ValueError, FileNotFoundError, ImportError) as exc:
        summary = result_to_dict(
            {"ligand_filename": ligand_filename, "smiles": smiles},
            "error",
            error=f"{type(exc).__name__}: {exc}",
        )

    summary["idx"] = idx
    summary["target"] = str(Path(ligand_filename).parent)
    summary["result_json"] = str(output_dir / f"result_{idx}.json")
    with (output_dir / f"result_{idx}.json").open("w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, default=str)
    return summary
