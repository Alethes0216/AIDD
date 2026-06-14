"""CIDD agents, independent from OpenBioMed internals."""

from __future__ import annotations

import logging
import os
import random
from typing import Any, Callable, List, Optional, Tuple

from aidd.cidd.prompts import PRIOR_KNOWLEDGE, SCAFFOLD_HOPPING_GUIDELINES, SIDE_CHAIN_METHODS
from aidd.cidd.results import InteractionReport
from aidd.cidd.tracing import MarkdownLLMTraceLogger
from aidd.llm.client import ChatMessage, LLMClient
from aidd.metrics.docking import DockingBackend, InteractionAnalyzer


def extract_dollar(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    parts = text.split("$$$")
    if len(parts) >= 3:
        return parts[1].strip()
    return None


class BaseAgent:
    def __init__(
        self,
        name: str,
        llm: LLMClient,
        system: Optional[str] = None,
        trace_logger: Optional[MarkdownLLMTraceLogger] = None,
    ) -> None:
        self.name = name
        self.llm = llm
        self.system = system
        self.trace_logger = trace_logger
        self.context: List[ChatMessage] = []

    def reset(self) -> None:
        self.context = []

    @staticmethod
    def _trace_enabled() -> bool:
        return os.getenv("CIDD_TRACE_LLM", "").lower() in {"1", "true", "yes", "on"}

    def chat(self, message: str, fresh: bool = False, temperature: Optional[float] = None) -> str:
        messages: List[ChatMessage] = []
        if self.system:
            messages.append(ChatMessage(role="system", content=self.system))
        if not fresh:
            messages.extend(self.context)
        messages.append(ChatMessage(role="user", content=message))
        if self._trace_enabled():
            logging.info("[CIDD-LLM] %s request fresh=%s", self.name, fresh)
        response = self.llm.complete(messages, temperature=temperature, stop=[])
        if self.trace_logger is not None:
            self.trace_logger.log_call(
                agent=self.name,
                messages=messages,
                response=response,
                fresh=fresh,
                temperature=temperature,
            )
        if not fresh:
            self.context.append(ChatMessage(role="user", content=message))
            self.context.append(ChatMessage(role="assistant", content=response))
        return response


class InteractionAgent(BaseAgent):
    SYSTEM = (
        "You are a structural biology expert. You read protein-ligand docking results "
        "and write concise critical analyses of binding modes."
    )

    def __init__(
        self,
        llm: LLMClient,
        docking_backend: DockingBackend,
        interaction_analyzer: InteractionAnalyzer,
        fragment_table: Callable[[Any], str],
        system: Optional[str] = None,
        trace_logger: Optional[MarkdownLLMTraceLogger] = None,
    ) -> None:
        super().__init__("InteractionAgent", llm, system=system, trace_logger=trace_logger)
        self.docking_backend = docking_backend
        self.interaction_analyzer = interaction_analyzer
        self.fragment_table = fragment_table
        self.ref_ligand: Any = None

    def set_ref_ligand(self, ref_ligand: Any) -> None:
        self.ref_ligand = ref_ligand

    def analyze(self, molecule: Any, pocket: Any, smiles_for_prompt: Optional[str] = None) -> Optional[InteractionReport]:
        try:
            score, docked_mol = self.docking_backend.dock(molecule, pocket, ref_ligand=self.ref_ligand)
            interaction_text = self.interaction_analyzer.analyze(docked_mol, pocket)
            frag_text = self.fragment_table(docked_mol)
        except (RuntimeError, ValueError, OSError, AttributeError) as exc:
            logging.warning("[CIDD] interaction analysis failed: %s", exc)
            return None

        smi = smiles_for_prompt or getattr(molecule, "smiles", None) or getattr(docked_mol, "smiles", "")
        match_prompt = f"""The interaction analysis results are as follows:
{interaction_text}

The atoms, coordinates and labels of the fragments are as follows:
{frag_text}

The SMILES string of the molecule is: {smi}

[Important] Using the information from the interaction analysis and the fragment labels, based on the coordinates matching, you need to identify the key fragment on the molecule that conduct the interaction with the protein pocket.

[Important] The format should be: which fragment can interact with which residue in the protein pocket. For example: The fragment 'ethanol' can interact with the residue 'ASP123' in the protein pocket.

[Important] It should be at fragment level, instead of atom level. You need to use the information from the fragment labels to identify which atom belongs to which fragment.
"""
        fragment_match = self.chat(match_prompt, fresh=True)
        report_prompt = f"""The interaction analysis results are as follows:
{interaction_text}

The information on which fragment can interact with which residue in the protein pocket is as follows:
{fragment_match}

The SMILES string of the molecule is: {smi}
The docking score of the molecule is: {score}

Based on the interaction, give analysis on the molecule-protein interaction. Please use critical thinking to analyze, pointing out both the good and the bad points.

[Important] Your response should also analyze what are key fragments in the molecule that are important for the interaction with the protein pocket.
"""
        report = self.chat(report_prompt)
        return InteractionReport(
            score=float(score),
            interaction_text=interaction_text,
            fragment_match=fragment_match,
            report=report,
            docked_molecule=docked_mol,
        )


class DesignAgent(BaseAgent):
    SYSTEM = (
        "You are a senior medicinal chemist. Given an interaction report you design "
        "concrete textual modifications that improve binding while keeping drug-likeness."
    )

    def __init__(
        self,
        llm: LLMClient,
        scaffold_hopping: bool = True,
        prior_knowledge: str = PRIOR_KNOWLEDGE,
        scaffold_hopping_text: str = SCAFFOLD_HOPPING_GUIDELINES,
        side_chain_text: str = SIDE_CHAIN_METHODS,
        extended_prompt: bool = False,
        system: Optional[str] = None,
        trace_logger: Optional[MarkdownLLMTraceLogger] = None,
    ) -> None:
        super().__init__("DesignAgent", llm, system=system, trace_logger=trace_logger)
        self.scaffold_hopping = scaffold_hopping
        self.prior_knowledge = prior_knowledge
        self.scaffold_hopping_text = scaffold_hopping_text
        self.side_chain_text = side_chain_text
        self.extended_prompt = extended_prompt

    def summarize_experience(self, prev_smis: List[str], prev_reflections: List[str]) -> str:
        if not prev_smis:
            return ""
        body = "The previous designs and reflections are as follows:\n"
        for smi, reflection in zip(prev_smis, prev_reflections):
            body += f"The smiles of the molecule is: {smi}\n"
            body += f"The reflection on the design is:\n{reflection}\n"
        body += "Based on the previous designs and reflections, summarize the experience and provide suggestions for the next design."
        return self.chat(body, fresh=True)

    def design(
        self,
        ori_smi: str,
        ori_report: str,
        prev_smis: List[str],
        prev_reflections: List[str],
        text_intent: Optional[str] = None,
        change_scaffold: Optional[bool] = None,
    ) -> str:
        if change_scaffold is None:
            change_scaffold = self.scaffold_hopping

        parts: List[str] = [
            "[Instruction]",
            f"This is the original molecule: {ori_smi}",
            f"This is the interaction analysis: {ori_report}",
        ]
        if text_intent:
            parts.append(f"The user's desired property is: {text_intent}")
        parts.append("Based on the pocket analysis and interaction analysis, design modifications to the original molecule.")
        parts.append("")
        if change_scaffold:
            parts.append("Your job is scaffold hopping: change the core scaffold structure while retaining key pharmacophores.")
            if self.extended_prompt:
                parts.append(self.scaffold_hopping_text)
        else:
            parts.append("Your job is side chain modification: change the type or position of substituent groups.")
            parts.append("Do not change its whole molecular structure or properties.")
            parts.append("For example: substituting a carboxyl group with a tetrazole group, replacing 3-F with 2-F, or replacing 3-F with 3-Cl.")
            parts.append(f"The side chain modification should be based on the following methods: {self.side_chain_text}")
        if self.extended_prompt:
            parts.append(self.prior_knowledge)
        parts.extend(
            [
                "[Design Objectives]",
                "1. The modified molecule should be more stable and easier to synthesize. New fragments should be common and stable.",
                "2. Retain key properties of the original molecule (shape, size, functionality).",
                "3. Maintain key interaction types with the same residues as the original molecule.",
                "4. Replace uncommon or unstable fragments with more common and stable counterparts (e.g., replace cyclohexadiene with benzene).",
                "5. The modified molecule should be more drug-like than the original.",
                "6. Must not contain aniline, hydrazine/azo, or Michael acceptor groups. Toxic structural alerts should be optimized out.",
                "",
                "[Design Requirements]",
                "1. Do not modify the molecule too much.",
                "2. Only give modification steps - do not generate SMILES yourself. Another agent will generate the new molecule based on your design.",
                "",
            ]
        )
        if prev_smis:
            experience = self.summarize_experience(prev_smis, prev_reflections)
            parts.extend(
                [
                    "[Experience Summary]",
                    "We have done some modifications before. Learn from previous designs and reflections.",
                    f"Summary of previous designs and reflections: {experience}",
                    "",
                ]
            )
        parts.append("Now, give us the modification suggestions and requirements:")
        return self.chat("\n".join(parts), fresh=True)

    def reflect(self, ori_smi: str, ori_report: str, new_smi: str, new_report: str, design: str) -> str:
        prompt = f"""[Instruction]
===============================================================================
This is the original molecule structure: {ori_smi}
This is the interaction analysis of this molecule and the protein pocket:
{ori_report}
===============================================================================
This is the modification design generated by you: {design}
This is the molecule structure designed by another agent based on your modification: {new_smi}
This is the interaction analysis generated by interaction expert agent:
{new_report}

Based on the interaction analysis, reflect on the modification and provide feedback on the design.
Previously, we asked you to modify a molecule to get a new molecule that binds better to the protein pocket.
We analyzed the binding of the new molecule to the protein pocket and compared it with the binding before modification.
Based on these analyses, you need to reflect on the previous modification and provide feedback on the design.
Besides, we hope you can find out which fragments inside the structure of these two molecules are useful for binding to the protein pocket.
===============================================================================
Please use critical thinking to analyze, pointing out both the good and the bad points. Your reflection is:"""
        return self.chat(prompt, fresh=True) or "failed to generate reflection"

    def choose(
        self,
        smiles: List[str],
        scores: List[float],
        reports: List[str],
        max_retries: int = 5,
        rng: Optional[random.Random] = None,
    ) -> Tuple[str, int, str]:
        content = (
            "[Instruction]\n"
            "Given a protein pocket and a number of different molecules, I need you to find a molecule that is best suited to bind this protein pocket. "
            "We will provide you with interaction reports for each molecule and protein pocket and ask you to make choices based on this information. "
            "You should consider both the binding analysis and whether the molecule has potential to be a real drug.\n"
            "You should consider that the designed molecules must not contain aniline, hydrazine/azo, or Michael acceptor groups. "
            "Toxic structural alerts should be identified and optimized out.\n"
            "You should output the reason and the smiles string of the chosen molecule. The smiles string should be enclosed in a pair of $$$. "
            "For example: ...(The reason) The chosen smiles is: $$$CCO$$$\n\n"
        )
        for smi, report in zip(smiles, reports):
            content += f"This is the molecule structure:\n{smi}\n"
            content += f"This is the interaction analysis of this molecule and the protein pocket:\n{report}\n"
            content += "===============================================================================\n\n"
        content += "Please think step by step: "

        last_response = ""
        for _ in range(max_retries):
            last_response = self.chat(content, fresh=True)
            picked = extract_dollar(last_response)
            if picked and picked in smiles:
                return picked, smiles.index(picked), last_response
        picker = rng or random
        index = picker.randint(0, len(smiles) - 1)
        return smiles[index], index, last_response


class MolGenAgent(BaseAgent):
    SYSTEM = "You are a chemistry assistant who converts modification proposals into valid SMILES."

    def __init__(
        self,
        llm: LLMClient,
        temperature: float = 1.0,
        system: Optional[str] = None,
        trace_logger: Optional[MarkdownLLMTraceLogger] = None,
    ) -> None:
        super().__init__("MolGenAgent", llm, system=system, trace_logger=trace_logger)
        self.temperature = temperature

    @staticmethod
    def _is_valid_smiles(smiles: str) -> bool:
        try:
            from rdkit import Chem
        except ImportError:
            return bool(smiles)
        return Chem.MolFromSmiles(smiles) is not None

    def generate(self, design: str, ori_smi: str, max_retries: int = 5) -> Tuple[Optional[str], int]:
        self.reset()
        first = (
            f"This is the original molecule:\n{ori_smi}\n"
            f"This is the modification designed by the design expert:\n{design}\n"
            "Change the molecule structure based on the modification designed by the design expert.\n"
            "Importantly, the modified molecule should be valid and make sense in the context of medicinal chemistry."
        )
        self.chat(first, temperature=self.temperature)
        response = self.chat(
            "Now please only return the smiles string of the generated molecule. "
            "The smiles string should be enclosed in a pair of $$$. For example: $$$cccc$$$",
            temperature=self.temperature,
        )
        for attempt in range(max_retries):
            candidate = extract_dollar(response)
            if candidate is not None and self._is_valid_smiles(candidate):
                return candidate, attempt
            response = self.chat(
                "Your previous generated molecule cannot be converted to a valid rdkit mol. "
                "For your new generation, please generate a valid molecule.\n"
                "Check whether there are unkekulized atoms, unclosed rings, explicit valence, or other issues.\n"
                "The generated new smiles string should be enclosed in a pair of $$$. For example: $$$CCO$$$",
                temperature=self.temperature,
            )
        return None, max_retries
