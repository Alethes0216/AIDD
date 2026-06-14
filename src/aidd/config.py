"""Configuration helpers for AIDD workflows."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
from typing import Optional


def load_env_file() -> None:
    """Load repo-local .env if python-dotenv is available."""

    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    repo_root = Path(__file__).resolve().parents[2]
    load_dotenv(repo_root / ".env")


@dataclass
class AIDDConfig:
    """Runtime paths shared by benchmark scripts and pipelines."""

    data_root: Optional[Path] = None
    output_dir: Path = Path("results")
    seed: int = 2025

    @classmethod
    def from_env(
        cls,
        data_root: Optional[str] = None,
        output_dir: Optional[str] = None,
        seed: int = 2025,
    ) -> "AIDDConfig":
        load_env_file()
        root = data_root or os.getenv("AIDD_DATA_ROOT") or os.getenv("CIDD_DATA_ROOT")
        out = output_dir or os.getenv("AIDD_OUTPUT_DIR") or "results"
        return cls(
            data_root=Path(root).expanduser() if root else None,
            output_dir=Path(out).expanduser(),
            seed=seed,
        )


@dataclass
class CIDDConfig:
    """CIDD generation settings, with defaults aligned to the reproduced flow."""

    llm: str = "deepseek-reasoner"
    temperature: float = 0.7
    molgen_temperature: float = 1.0
    scaffold_hopping: bool = True
    num_rounds: int = 5
    molgen_max_retries: int = 5
    choose_min_candidates: int = 3
    seed: int = 2025
    use_text_intent: bool = False
    use_system_prompts: bool = False
    use_extended_design_prompt: bool = False
