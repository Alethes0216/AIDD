from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import types

from aidd.metrics.docking import PLIPInteractionAnalyzer


def test_write_complex_pdb_removes_intermediate_terminal_records(tmp_path: Path) -> None:
    protein_pdb = tmp_path / "protein.pdb"
    ligand_pdb = tmp_path / "ligand.pdb"
    combined_pdb = tmp_path / "complex.pdb"
    protein_pdb.write_text("ATOM      1  N   ALA A   1\nEND\n", encoding="utf-8")
    ligand_pdb.write_text("HETATM    1  C1  LIG B   1\nMASTER\nEND\n", encoding="utf-8")

    PLIPInteractionAnalyzer._write_complex_pdb(str(protein_pdb), str(ligand_pdb), str(combined_pdb))

    assert combined_pdb.read_text(encoding="utf-8").splitlines() == [
        "ATOM      1  N   ALA A   1",
        "HETATM    1  C1  LIG B   1",
        "END",
    ]


def test_analyze_reports_all_plip_interaction_keys(monkeypatch, tmp_path: Path) -> None:
    class FakeBindingSiteReport:
        def __init__(self, binding_site: str) -> None:
            self.binding_site = binding_site

        def generate_txt(self) -> list[str]:
            return [f"report for {self.binding_site}"]

    class FakePDBComplex:
        def __init__(self) -> None:
            self.interaction_sets = {
                "LIG:A:500": "lig-site",
                "UNL:A:1": "unl-site",
            }
            self.loaded_path = None

        def load_pdb(self, path: str) -> None:
            self.loaded_path = path

        def analyze(self) -> None:
            pass

    report_module = types.ModuleType("plip.exchange.report")
    report_module.BindingSiteReport = FakeBindingSiteReport
    preparation_module = types.ModuleType("plip.structure.preparation")
    preparation_module.PDBComplex = FakePDBComplex
    monkeypatch.setitem(sys.modules, "plip", types.ModuleType("plip"))
    monkeypatch.setitem(sys.modules, "plip.exchange", types.ModuleType("plip.exchange"))
    monkeypatch.setitem(sys.modules, "plip.exchange.report", report_module)
    monkeypatch.setitem(sys.modules, "plip.structure", types.ModuleType("plip.structure"))
    monkeypatch.setitem(sys.modules, "plip.structure.preparation", preparation_module)

    ligand_sdf = tmp_path / "ligand.sdf"
    ligand_pdb = tmp_path / "ligand_cidd_lig.pdb"
    protein_pdb = tmp_path / "protein.pdb"
    ligand_sdf.write_text("sdf\n", encoding="utf-8")
    protein_pdb.write_text("ATOM      1  N   ALA A   1\nEND\n", encoding="utf-8")

    def fake_run(*args, **kwargs):
        del args, kwargs
        ligand_pdb.write_text("HETATM    1  C1  LIG B   1\nEND\n", encoding="utf-8")
        return subprocess.CompletedProcess(["obabel"], 0)

    monkeypatch.setattr(subprocess, "run", fake_run)

    class FakeMolecule:
        def _add_name(self) -> None:
            pass

        def save_sdf(self, overwrite: bool = False) -> str:
            del overwrite
            return str(ligand_sdf)

    class FakeProtein:
        def save_pdb(self) -> str:
            return str(protein_pdb)

    text = PLIPInteractionAnalyzer().analyze(FakeMolecule(), FakeProtein())

    assert "LIG:A:500\nreport for lig-site\n" in text
    assert "UNL:A:1\nreport for unl-site\n" in text
