from aidd.cidd.agents import DesignAgent, MolGenAgent
from aidd.llm.client import MockLLMClient


def test_mock_llm_agent_does_not_call_external_api() -> None:
    llm = MockLLMClient(responses=["ack", "$$$CCO$$$"])
    agent = MolGenAgent(llm)

    smiles, retries = agent.generate("replace methyl with hydroxyl", "CC")

    assert smiles == "CCO"
    assert retries == 0
    assert len(llm.calls) == 2


def test_choose_prompt_keeps_cidd_drug_safety_criteria() -> None:
    llm = MockLLMClient(responses=["The chosen smiles is: $$$CCO$$$"])
    agent = DesignAgent(llm)

    agent.choose(["CCO"], [-7.0], ["good interactions"])

    prompt = llm.calls[0][-1].content
    assert "potential to be a real drug" in prompt
    assert "aniline, hydrazine/azo, or Michael acceptor" in prompt


def test_molgen_retry_prompt_keeps_cidd_validity_checks(monkeypatch) -> None:
    llm = MockLLMClient(responses=["ack", "$$$not valid$$$", "$$$CCO$$$"])
    agent = MolGenAgent(llm)
    attempts = iter([False, True])
    monkeypatch.setattr(agent, "_is_valid_smiles", lambda smiles: next(attempts))

    smiles, retries = agent.generate("replace methyl with hydroxyl", "CC")

    assert smiles == "CCO"
    assert retries == 1
    retry_prompt = llm.calls[-1][-1].content
    assert "unclosed rings" in retry_prompt
    assert "explicit valence" in retry_prompt
