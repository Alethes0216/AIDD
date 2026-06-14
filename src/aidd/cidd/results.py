"""Result dataclasses for CIDD generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class InteractionReport:
    score: float
    interaction_text: str
    fragment_match: str
    report: str
    docked_molecule: Any


@dataclass
class MoleculeCandidate:
    smiles: str
    score: float
    report: str
    docked_molecule: Any
    design: str = ""
    reflection: str = ""
    retries: int = 0
    interaction_text: str = ""
    fragment_match: str = ""


@dataclass
class GenerationResult:
    original_smiles: str
    original_report: Optional[InteractionReport]
    candidates: List[MoleculeCandidate] = field(default_factory=list)
    chosen: Optional[MoleculeCandidate] = None
    status: str = "init"
    reason: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def optimized_molecule(self) -> Any:
        return self.chosen.docked_molecule if self.chosen is not None else None


def write_cidd_trace(result: GenerationResult, path: str | Path) -> None:
    """Write a CIDD-style molecule trace text file."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    original_score = ""
    original_interaction = ""
    if result.original_report is not None:
        original_score = str(result.original_report.score)
        original_interaction = result.original_report.interaction_text

    with open(output, "w", encoding="utf-8") as file:
        for idx, candidate in enumerate(result.candidates, start=1):
            file.write("#" * 20 + f"Scaffold Round {idx}" + "#" * 20 + "\n")
            file.write("Original ligand: " + result.original_smiles + "\n")
            file.write("New ligand: " + candidate.smiles + "\n")
            file.write("############# Design: #############\n")
            file.write(candidate.design + "\n")
            file.write("############# Original Docking Score: #############\n")
            file.write(original_score + "\n")
            file.write("############# Original Interaction report: #############\n")
            file.write(original_interaction + "\n")
            file.write("############# New Docking Score: #############\n")
            file.write(str(candidate.score) + "\n")
            file.write("############# New Interaction Report: #############\n")
            file.write((candidate.interaction_text or candidate.report) + "\n")
            file.write("############# Failed Count: #############\n")
            file.write(str(candidate.retries) + "\n")

        if result.chosen is not None:
            file.write("\n" + "#" * 20 + "Scaffold Chosen Molecule part" + "#" * 20 + "\n")
            file.write("The chosen molecule is: " + result.chosen.smiles + "\n")
            file.write("The docking score of the chosen molecule is: " + str(result.chosen.score) + "\n")
            file.write("The reason for choosing the molecule is: " + result.reason + "\n")
        elif result.reason:
            file.write("\n" + "#" * 20 + "fail to choose" + "#" * 20 + "\n")
            file.write(result.reason + "\n")
