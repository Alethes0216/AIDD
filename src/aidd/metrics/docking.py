"""Optional docking and interaction-analysis backends."""

from __future__ import annotations

from dataclasses import dataclass
import contextlib
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Protocol, Tuple

from aidd.adapters import openbiomed as obm


class OptionalBackendUnavailableError(RuntimeError):
    """Raised when an optional scientific backend is missing at call time."""


class DockingBackend(Protocol):
    def dock(self, molecule: Any, pocket: Any, ref_ligand: Any = None) -> Tuple[float, Any]:
        ...


class InteractionAnalyzer(Protocol):
    def analyze(self, docked_molecule: Any, pocket: Any) -> str:
        ...


@dataclass
class MockDockingBackend:
    score: float = -7.0

    def dock(self, molecule: Any, pocket: Any, ref_ligand: Any = None) -> Tuple[float, Any]:
        del pocket, ref_ligand
        return self.score, molecule


@dataclass
class MockInteractionAnalyzer:
    text: str = "Mock interaction report"

    def analyze(self, docked_molecule: Any, pocket: Any) -> str:
        del docked_molecule, pocket
        return self.text


class CIDDVinaDockingBackend:
    """CIDD-aligned Vina docking backend.

    This is intentionally not imported from OpenBioMed internals.  It uses
    OpenBioMed data objects through the adapter and imports Vina/OpenBabel/etc.
    only inside ``dock``.
    """

    def __init__(
        self,
        work_dir: str | Path = "tmp",
        exhaustiveness: int = 16,
        n_poses: int = 20,
        num_conformers: int = 3,
        seed: int = 42,
    ) -> None:
        self.work_dir = Path(work_dir)
        self.exhaustiveness = exhaustiveness
        self.n_poses = n_poses
        self.num_conformers = num_conformers
        self.seed = seed

    def dock(self, molecule: Any, pocket: Any, ref_ligand: Any = None) -> Tuple[float, Any]:
        try:
            import numpy as np
            from meeko import MoleculePreparation
            from openbabel import pybel
            from rdkit import Chem
            from rdkit.Chem import AllChem
            from vina import Vina
            import AutoDockTools
        except ImportError as exc:
            raise OptionalBackendUnavailableError(
                "CIDD docking requires numpy, rdkit, vina, meeko, openbabel, and AutoDockTools."
            ) from exc

        protein = getattr(pocket, "orig_protein", None) or pocket
        obm.ensure_rdmol(molecule)
        gen_rdmol = Chem.Mol(molecule.rdmol)
        gen_rdmol = Chem.AddHs(gen_rdmol, addCoords=False)
        AllChem.EmbedMultipleConfs(
            gen_rdmol,
            numConfs=self.num_conformers,
            randomSeed=self.seed,
        )
        try:
            AllChem.MMFFOptimizeMoleculeConfs(gen_rdmol)
        except (ValueError, RuntimeError):
            pass
        gen_rdmol = Chem.RemoveHs(gen_rdmol)
        gen_rdmol = Chem.AddHs(gen_rdmol, addCoords=True)
        if gen_rdmol.GetNumConformers() == 0:
            raise OptionalBackendUnavailableError("RDKit failed to create a ligand conformer.")

        if ref_ligand is not None:
            obm.ensure_rdmol(ref_ligand)
            obm.ensure_conformer(ref_ligand)
            ref_pos = np.array(ref_ligand.conformer)
        else:
            ref_pos = gen_rdmol.GetConformer(0).GetPositions()
        center = (ref_pos.max(0) + ref_pos.min(0)) / 2

        self.work_dir.mkdir(parents=True, exist_ok=True)
        molecule._add_name()
        base = self.work_dir / f"{molecule.name}_cidd"
        sdf_file = base.with_suffix(".sdf")
        writer = Chem.SDWriter(str(sdf_file))
        writer.write(gen_rdmol)
        writer.close()

        pdb_file = protein.save_pdb()
        prot_pqr = pdb_file.replace(".pdb", ".pqr")
        prot_pdbqt = pdb_file.replace(".pdb", ".pdbqt")
        python_path = sys.executable
        conda_env_root = os.path.dirname(os.path.dirname(python_path))
        pdb2pqr_path = os.path.join(conda_env_root, "bin", "pdb2pqr30")
        if not os.path.exists(prot_pqr):
            subprocess.run(
                [pdb2pqr_path, "--ff=AMBER", pdb_file, prot_pqr],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        if not os.path.exists(prot_pdbqt):
            prepare_receptor = os.path.join(AutoDockTools.__path__[0], "Utilities24/prepare_receptor4.py")
            subprocess.run(
                ["python3", prepare_receptor, "-r", prot_pqr, "-o", prot_pdbqt],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )

        lig_pdbqt = str(sdf_file).replace(".sdf", ".pdbqt")
        try:
            ob_mol = next(pybel.readfile("sdf", str(sdf_file)))
            with open(os.devnull, "w", encoding="utf-8") as devnull:
                with contextlib.redirect_stdout(devnull):
                    preparator = MoleculePreparation()
                    preparator.prepare(ob_mol.OBMol)
                    preparator.write_pdbqt_file(lig_pdbqt)
        except (StopIteration, OSError, RuntimeError, ValueError) as exc:
            raise OptionalBackendUnavailableError(f"Meeko/OpenBabel ligand preparation failed: {exc}") from exc

        v = Vina(sf_name="vina", seed=0, verbosity=0, cpu=1)
        v.set_receptor(prot_pdbqt)
        v.set_ligand_from_file(lig_pdbqt)
        v.compute_vina_maps(center=list(center), box_size=[20.0, 20.0, 20.0])
        v.dock(exhaustiveness=self.exhaustiveness, n_poses=self.n_poses)
        score = float(v.energies(n_poses=1)[0][0])
        pose_file = str(base) + "_docked.pdbqt"
        v.write_pose(pose_file, overwrite=True)
        return score, obm.load_openbiomed().Molecule.from_pdbqt_file(pose_file)


class PLIPInteractionAnalyzer:
    """CIDD-aligned PLIP interaction analyzer using the obabel + concat path."""

    @staticmethod
    def _write_complex_pdb(protein_pdb: str, ligand_pdb: str, combined_pdb: str) -> None:
        """Write a protein-ligand complex without terminal records in the middle."""
        terminal_records = ("END", "MASTER")
        with open(combined_pdb, "w", encoding="utf-8") as out:
            for path in (protein_pdb, ligand_pdb):
                with open(path, "r", encoding="utf-8") as src:
                    for line in src:
                        if line.startswith(terminal_records):
                            continue
                        out.write(line)
            out.write("END\n")

    def analyze(self, docked_molecule: Any, pocket: Any) -> str:
        try:
            from plip.exchange.report import BindingSiteReport
            from plip.structure.preparation import PDBComplex
        except ImportError as exc:
            raise OptionalBackendUnavailableError("PLIP is required for interaction analysis.") from exc

        protein = getattr(pocket, "orig_protein", None) or pocket
        docked_molecule._add_name()
        ligand_sdf = docked_molecule.save_sdf(overwrite=True)
        ligand_pdb = ligand_sdf.replace(".sdf", "_cidd_lig.pdb")
        proc = subprocess.run(
            ["obabel", ligand_sdf, "-O", ligand_pdb],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=60,
        )
        if proc.returncode != 0 or not os.path.exists(ligand_pdb):
            raise OptionalBackendUnavailableError("OpenBabel failed to convert ligand SDF to PDB.")

        protein_pdb = protein.save_pdb()
        combined_pdb = ligand_pdb.replace("_cidd_lig.pdb", "_cidd_complex.pdb")
        self._write_complex_pdb(protein_pdb, ligand_pdb, combined_pdb)

        pdb_complex = PDBComplex()
        pdb_complex.load_pdb(combined_pdb)
        pdb_complex.analyze()
        report_text = ""
        for key in sorted(pdb_complex.interaction_sets):
            binding_site = pdb_complex.interaction_sets[key]
            report = BindingSiteReport(binding_site)
            report_text += f"{key}\n{';'.join(report.generate_txt())}\n"
        return report_text
