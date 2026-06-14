"""CIDD generation pipeline."""

from __future__ import annotations

import logging
import random
from typing import Any, Callable, Optional

from aidd.adapters import openbiomed as obm
from aidd.cidd.agents import DesignAgent, InteractionAgent, MolGenAgent
from aidd.cidd.results import GenerationResult, MoleculeCandidate
from aidd.cidd.tracing import MarkdownLLMTraceLogger
from aidd.config import CIDDConfig
from aidd.llm.client import LLMClient, create_llm_client
from aidd.metrics.docking import (
    CIDDVinaDockingBackend,
    DockingBackend,
    InteractionAnalyzer,
    PLIPInteractionAnalyzer,
)


class CIDDGenerationPipeline:
    """Lightly coupled CIDD reproduction pipeline.

    OpenBioMed-specific construction is confined to the adapter defaults.
    Tests can inject molecule factories, docking backends, interaction
    analyzers, and LLM clients.
    """

    def __init__(
        self,
        config: Optional[CIDDConfig] = None,
        llm_client: Optional[LLMClient] = None,
        molgen_llm_client: Optional[LLMClient] = None,
        docking_backend: Optional[DockingBackend] = None,
        interaction_analyzer: Optional[InteractionAnalyzer] = None,
        molecule_factory: Optional[Callable[[str], Any]] = None,
        fragment_table: Optional[Callable[[Any], str]] = None,
        trace_logger: Optional[MarkdownLLMTraceLogger] = None,
    ) -> None:
        self.config = config or CIDDConfig()
        self.llm_client = llm_client or create_llm_client(self.config.llm, self.config.temperature)
        self.molgen_llm_client = molgen_llm_client or (
            create_llm_client(self.config.llm, self.config.molgen_temperature)
            if abs(self.config.molgen_temperature - self.config.temperature) > 1e-6
            else self.llm_client
        )
        self.docking_backend = docking_backend or CIDDVinaDockingBackend()
        self.interaction_analyzer = interaction_analyzer or PLIPInteractionAnalyzer()
        self.molecule_factory = molecule_factory or obm.molecule_from_smiles
        self.fragment_table = fragment_table or obm.fragment_table
        self.trace_logger = trace_logger

    def set_trace_logger(self, trace_logger: Optional[MarkdownLLMTraceLogger]) -> None:
        self.trace_logger = trace_logger

    def _trace_phase(self, phase: str, round_idx: Optional[int] = None) -> None:
        if self.trace_logger is not None:
            self.trace_logger.set_context(phase=phase, round_idx=round_idx)

    def _make_agents(self) -> tuple[InteractionAgent, DesignAgent, MolGenAgent]:
        sys_inter = InteractionAgent.SYSTEM if self.config.use_system_prompts else None
        sys_design = DesignAgent.SYSTEM if self.config.use_system_prompts else None
        sys_molgen = MolGenAgent.SYSTEM if self.config.use_system_prompts else None
        return (
            InteractionAgent(
                self.llm_client,
                docking_backend=self.docking_backend,
                interaction_analyzer=self.interaction_analyzer,
                fragment_table=self.fragment_table,
                system=sys_inter,
                trace_logger=self.trace_logger,
            ),
            DesignAgent(
                self.llm_client,
                scaffold_hopping=self.config.scaffold_hopping,
                extended_prompt=self.config.use_extended_design_prompt,
                system=sys_design,
                trace_logger=self.trace_logger,
            ),
            MolGenAgent(
                self.molgen_llm_client,
                temperature=self.config.molgen_temperature,
                system=sys_molgen,
                trace_logger=self.trace_logger,
            ),
        )

    def run(self, molecule: Any, pocket: Any, text: Optional[Any] = None) -> GenerationResult:
        rng = random.Random(self.config.seed)
        inter_agent, design_agent, molgen_agent = self._make_agents()

        ref_ligand = obm.get_ref_ligand(pocket)
        if ref_ligand is None and getattr(molecule, "conformer", None) is not None:
            ref_ligand = molecule
        inter_agent.set_ref_ligand(ref_ligand)

        ori_smi = getattr(molecule, "smiles", "")
        result = GenerationResult(
            original_smiles=ori_smi,
            original_report=None,
            status="init",
            metadata={"num_rounds": self.config.num_rounds},
        )

        self._trace_phase("original_interaction_analysis", None)
        original = inter_agent.analyze(molecule, pocket)
        result.original_report = original
        if original is None:
            result.status = "failed_original_analysis"
            result.reason = "Failed to dock/analyze original molecule."
            return result

        text_intent: Optional[str] = None
        if self.config.use_text_intent:
            text_intent = getattr(text, "text", None) if text is not None else None

        prev_smis: list[str] = []
        prev_reflections: list[str] = []
        for round_idx in range(self.config.num_rounds):
            trace_round = round_idx + 1
            try:
                self._trace_phase("design_modification", trace_round)
                design = design_agent.design(
                    ori_smi=ori_smi,
                    ori_report=original.report,
                    prev_smis=prev_smis,
                    prev_reflections=prev_reflections,
                    text_intent=text_intent,
                )
                self._trace_phase("molecule_generation", trace_round)
                new_smi, retries = molgen_agent.generate(
                    design,
                    ori_smi,
                    max_retries=self.config.molgen_max_retries,
                )
                if not new_smi:
                    continue
                new_molecule = self.molecule_factory(new_smi)
                self._trace_phase("candidate_interaction_analysis", trace_round)
                new_report = inter_agent.analyze(new_molecule, pocket, smiles_for_prompt=new_smi)
                if new_report is None:
                    continue
                self._trace_phase("design_reflection", trace_round)
                reflection = design_agent.reflect(
                    ori_smi=ori_smi,
                    ori_report=original.report,
                    new_smi=new_smi,
                    new_report=new_report.report,
                    design=design,
                )
                candidate = MoleculeCandidate(
                    smiles=new_smi,
                    score=new_report.score,
                    report=new_report.report,
                    docked_molecule=new_report.docked_molecule,
                    design=design,
                    reflection=reflection,
                    retries=retries,
                    interaction_text=new_report.interaction_text,
                    fragment_match=new_report.fragment_match,
                )
                result.candidates.append(candidate)
                prev_smis.append(new_smi)
                prev_reflections.append(reflection)
            except (RuntimeError, ValueError, AttributeError) as exc:
                logging.warning("[CIDD] round %s failed: %s", round_idx, exc)
                continue

        if not result.candidates:
            result.status = "no_candidates"
            result.reason = "No valid candidates were generated."
            return result
        if len(result.candidates) < self.config.choose_min_candidates:
            result.status = "too_few_candidates"
            result.reason = (
                f"Only {len(result.candidates)} candidates generated; "
                f"need at least {self.config.choose_min_candidates}."
            )
            return result

        try:
            smiles = [candidate.smiles for candidate in result.candidates]
            scores = [candidate.score for candidate in result.candidates]
            reports = [candidate.report for candidate in result.candidates]
            self._trace_phase("choose_final_candidate", self.config.num_rounds)
            _chosen_smi, chosen_idx, reason = design_agent.choose(smiles, scores, reports, rng=rng)
        except (RuntimeError, ValueError, IndexError) as exc:
            chosen_idx = min(range(len(result.candidates)), key=lambda idx: result.candidates[idx].score)
            reason = f"choose-step error, fell back to best Vina: {exc}"

        result.chosen = result.candidates[chosen_idx]
        result.status = "ok"
        result.reason = reason
        return result
