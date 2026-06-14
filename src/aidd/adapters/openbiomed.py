"""Lazy OpenBioMed adapter.

This module is the only general-purpose place where AIDD imports
``open_biomed``.  The rest of the code works with duck-typed molecule/protein
objects so tests can run without heavy scientific toolchains.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Any, Dict, List, Optional


class OpenBioMedUnavailableError(ImportError):
    """Raised when an OpenBioMed API is needed but unavailable."""


@dataclass(frozen=True)
class OpenBioMedAPIs:
    Molecule: Any
    Protein: Any
    Pocket: Any
    Text: Any
    calc_mol_fragment: Any
    calc_vina_molecule_metrics: Optional[Any] = None


def load_openbiomed(require_metrics: bool = False) -> OpenBioMedAPIs:
    """Load the small OpenBioMed API surface that AIDD intentionally uses."""

    try:
        data_mod = import_module("open_biomed.data")
    except ImportError as exc:
        raise OpenBioMedUnavailableError(
            "OpenBioMed is not importable. Install it first, e.g. `pip install -e /path/to/OpenBioMed`."
        ) from exc

    missing: List[str] = []
    attrs: Dict[str, Any] = {}
    for name in ("Molecule", "Protein", "Pocket", "Text", "calc_mol_fragment"):
        value = getattr(data_mod, name, None)
        if value is None:
            missing.append(f"open_biomed.data.{name}")
        attrs[name] = value

    metrics_fn: Optional[Any] = None
    if require_metrics:
        try:
            metrics_mod = import_module("open_biomed.tasks.aidd_tasks.structure_based_drug_design")
            metrics_fn = getattr(metrics_mod, "calc_vina_molecule_metrics", None)
        except ImportError as exc:
            raise OpenBioMedUnavailableError(
                "OpenBioMed Vina metric module is unavailable: "
                "open_biomed.tasks.aidd_tasks.structure_based_drug_design"
            ) from exc
        if metrics_fn is None:
            missing.append(
                "open_biomed.tasks.aidd_tasks.structure_based_drug_design.calc_vina_molecule_metrics"
            )

    if missing:
        raise OpenBioMedUnavailableError("Missing expected OpenBioMed API(s): " + ", ".join(missing))

    return OpenBioMedAPIs(calc_vina_molecule_metrics=metrics_fn, **attrs)


def molecule_from_smiles(smiles: str) -> Any:
    return load_openbiomed().Molecule.from_smiles(smiles)


def molecule_from_sdf(path: str | Path) -> Any:
    return load_openbiomed().Molecule.from_sdf_file(str(path))


def protein_from_pdb(path: str | Path) -> Any:
    return load_openbiomed().Protein.from_pdb_file(str(path))


def pocket_from_protein_ref_ligand(protein: Any, ref_ligand: Any) -> Any:
    return load_openbiomed().Pocket.from_protein_ref_ligand(protein, ref_ligand)


def text_from_str(text: str) -> Any:
    return load_openbiomed().Text.from_str(text)


def smiles_of(molecule: Any) -> str:
    value = getattr(molecule, "smiles", None)
    if value is None:
        raise ValueError("Molecule-like object does not expose a `smiles` attribute.")
    return str(value)


def set_ref_ligand(pocket: Any, ref_ligand: Any) -> None:
    setattr(pocket, "_cidd_ref_ligand", ref_ligand)


def get_ref_ligand(pocket: Any) -> Any:
    return getattr(pocket, "_cidd_ref_ligand", None)


def ensure_rdmol(molecule: Any) -> None:
    if getattr(molecule, "rdmol", None) is None and hasattr(molecule, "_add_rdmol"):
        molecule._add_rdmol()


def ensure_conformer(molecule: Any) -> None:
    if getattr(molecule, "conformer", None) is None and hasattr(molecule, "_add_conformer"):
        molecule._add_conformer(mode="3D")


def fragment_table(molecule: Any) -> str:
    """Return CIDD's fragment text layout using OpenBioMed + RDKit."""

    apis = load_openbiomed()
    try:
        import numpy as np
        from rdkit import Chem
    except ImportError as exc:
        raise OpenBioMedUnavailableError("RDKit and NumPy are required for fragment_table().") from exc

    ensure_rdmol(molecule)
    ensure_conformer(molecule)
    atom2frag = np.array(apis.calc_mol_fragment(molecule))
    n_frag = int(atom2frag.max()) + 1 if len(atom2frag) > 0 else 0
    frag_smiles: List[str] = []
    for frag_id in range(n_frag):
        frag_idx = np.where(atom2frag == frag_id)[0].tolist()
        frag_smiles.append(Chem.MolFragmentToSmiles(molecule.rdmol, frag_idx, kekuleSmiles=True))

    lines: List[str] = []
    for atom_idx in range(molecule.get_num_atoms()):
        symbol = molecule.rdmol.GetAtomWithIdx(atom_idx).GetSymbol()
        x, y, z = molecule.conformer[atom_idx]
        lines.append(f"{atom_idx} {symbol} {x} {y} {z} {frag_smiles[atom2frag[atom_idx]]}")
    return "\n".join(lines) + ("\n" if lines else "")
