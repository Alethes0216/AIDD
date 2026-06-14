from aidd.cidd.pipeline import CIDDGenerationPipeline
from aidd.cidd.tracing import MarkdownLLMTraceLogger
from aidd.config import CIDDConfig
from aidd.llm.client import MockLLMClient
from aidd.metrics.docking import MockDockingBackend, MockInteractionAnalyzer


class FakeMolecule:
    def __init__(self, smiles: str) -> None:
        self.smiles = smiles
        self.conformer = None


class FakePocket:
    pass


def test_pipeline_smoke_with_mocks() -> None:
    llm = MockLLMClient()
    pipeline = CIDDGenerationPipeline(
        config=CIDDConfig(num_rounds=2, choose_min_candidates=1),
        llm_client=llm,
        molgen_llm_client=llm,
        docking_backend=MockDockingBackend(),
        interaction_analyzer=MockInteractionAnalyzer(),
        molecule_factory=FakeMolecule,
        fragment_table=lambda molecule: "0 C 0.0 0.0 0.0 C\n",
    )

    result = pipeline.run(FakeMolecule("CC"), FakePocket())

    assert result.status == "ok"
    assert result.chosen is not None
    assert result.chosen.smiles == "CCO"
    assert result.optimized_molecule is not None


def test_pipeline_writes_llm_trace_with_round_and_agent(tmp_path) -> None:
    llm = MockLLMClient()
    trace_path = tmp_path / "llm_trace.md"
    pipeline = CIDDGenerationPipeline(
        config=CIDDConfig(num_rounds=1, choose_min_candidates=1),
        llm_client=llm,
        molgen_llm_client=llm,
        docking_backend=MockDockingBackend(),
        interaction_analyzer=MockInteractionAnalyzer(),
        molecule_factory=FakeMolecule,
        fragment_table=lambda molecule: "0 C 0.0 0.0 0.0 C\n",
        trace_logger=MarkdownLLMTraceLogger(trace_path, sample_idx=0, ligand_filename="fake.sdf"),
    )

    result = pipeline.run(FakeMolecule("CC"), FakePocket())

    trace = trace_path.read_text(encoding="utf-8")
    assert result.status == "ok"
    assert "InteractionAgent" in trace
    assert "DesignAgent" in trace
    assert "MolGenAgent" in trace
    assert "original_interaction_analysis" in trace
    assert "molecule_generation" in trace
    assert "Mock CIDD response" in trace
