"""LLM trace logging helpers for CIDD reproduction runs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

from aidd.llm.client import ChatMessage


@dataclass
class TraceContext:
    sample_idx: Optional[int] = None
    ligand_filename: str = ""
    round_idx: Optional[int] = None
    phase: str = ""


class MarkdownLLMTraceLogger:
    """Append-only markdown trace for every LLM call in a CIDD run."""

    def __init__(self, path: str | Path, sample_idx: Optional[int] = None, ligand_filename: str = "") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.context = TraceContext(sample_idx=sample_idx, ligand_filename=ligand_filename)
        self.call_idx = 0
        self.path.write_text(self._header(), encoding="utf-8")

    def _header(self) -> str:
        now = datetime.now(timezone.utc).isoformat()
        lines = [
            "# CIDD LLM Trace",
            "",
            f"- created_at_utc: `{now}`",
        ]
        if self.context.sample_idx is not None:
            lines.append(f"- sample_idx: `{self.context.sample_idx}`")
        if self.context.ligand_filename:
            lines.append(f"- ligand_filename: `{self.context.ligand_filename}`")
        lines.append("")
        return "\n".join(lines)

    def set_context(
        self,
        *,
        round_idx: Optional[int] = None,
        phase: Optional[str] = None,
        sample_idx: Optional[int] = None,
        ligand_filename: Optional[str] = None,
    ) -> None:
        self.context.round_idx = round_idx
        if phase is not None:
            self.context.phase = phase
        if sample_idx is not None:
            self.context.sample_idx = sample_idx
        if ligand_filename is not None:
            self.context.ligand_filename = ligand_filename

    def log_call(
        self,
        *,
        agent: str,
        messages: Sequence[ChatMessage],
        response: str,
        fresh: bool,
        temperature: Optional[float],
    ) -> None:
        self.call_idx += 1
        now = datetime.now(timezone.utc).isoformat()
        round_text = "original" if self.context.round_idx is None else str(self.context.round_idx)
        lines = [
            f"## Call {self.call_idx}: {agent}",
            "",
            f"- time_utc: `{now}`",
            f"- sample_idx: `{self.context.sample_idx}`",
            f"- round: `{round_text}`",
            f"- phase: `{self.context.phase}`",
            f"- fresh_context: `{fresh}`",
            f"- temperature: `{temperature}`",
            "",
            "### Messages Sent To API",
            "",
        ]
        for idx, msg in enumerate(messages, start=1):
            lines.extend(
                [
                    f"#### Message {idx}: `{msg.role}`",
                    "",
                    "````text",
                    msg.content,
                    "````",
                    "",
                ]
            )
        lines.extend(
            [
                "### Response",
                "",
                "````text",
                response,
                "````",
                "",
            ]
        )
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
            fh.flush()
