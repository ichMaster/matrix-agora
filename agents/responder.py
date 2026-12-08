"""The reply engine seam (v4.1): one interface for every engine, so later ones (Claude, Lumi) plug in.

`GeminiResponder` keeps the v1.1–v3 contract exactly — the system instruction in the ARCHITECTURE §Prompt
assembly order and the `"Name: text"` transcript — and adds the finish reason, so a reply cut by the token cap is
trimmed to its last complete sentence (never sent mid-sentence).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

from agents.logic import build_transcript

SENTENCE_END = re.compile(r"[.!?…](?:[»\")\]]*)(?=\s|$)")


@dataclass(frozen=True)
class Turn:
    lines: list[tuple[str, str]]  # the context window, (speaker, text), oldest first
    instruction: str | None       # the system instruction (None: the engine owns its identity)
    max_tokens: int
    kind: str = "reply"
    effort: str | None = None     # v4.5: a higher reasoning effort for an engine that has one (Claude the philosopher)
    toolset: str | None = None    # v4.5: "news" — Claude's news call, with the Guardian's tools only


@dataclass(frozen=True)
class Reply:
    text: str
    finish: str = "stop"  # "stop" | "max_tokens"
    usage: dict = field(default_factory=dict)


class Responder(Protocol):
    async def respond(self, turn: Turn) -> Reply | None: ...


# v5.8 — the kinds that are the agent's own answers: they go on its reply model; every other kind (the summary, the
# memories, the plans, the today block, the mood, the sky, the facts) stays on GEMINI_MODEL. v10.1: `stage` — an
# actor's line on the Stage, an answer like an Agora reply
ANSWER_KINDS = ("reply", "private", "private_nudge", "stage")


class LlmResponder:
    """Wraps the model seam — `GeminiClient`, or from v7.1 `ClaudeClient` (`agents/claude_sdk.py`), which has the same
    calls; usage accounting stays in its sink, unchanged."""

    def __init__(self, llm) -> None:
        self.llm = llm

    async def respond(self, turn: Turn) -> Reply | None:
        transcript = build_transcript(turn.lines)
        complete = getattr(self.llm, "complete", None)
        if complete is None:  # a seam with only generate() (older fakes): never cut
            text = await self.llm.generate(transcript, turn.instruction, max_output_tokens=turn.max_tokens,
                                           kind=turn.kind)
            return Reply(text) if text else None
        reply = getattr(self.llm, "reply", None) if turn.kind in ANSWER_KINDS else None
        call = reply or complete  # v5.8: an answer on the reply model
        out = await call(transcript, turn.instruction, max_output_tokens=turn.max_tokens, kind=turn.kind)
        return Reply(*out) if out else None


GeminiResponder = LlmResponder  # its v4.1 name


def responder_for(engine: str, llm) -> Responder:
    """The responder over an agent's model client: `gemini`, or `claude-sdk` for every agent on Claude but Claude
    himself (v7.1 — he has `ClaudeSdkResponder`, his tools and his folder)."""
    if engine in ("gemini", "claude-sdk"):
        return LlmResponder(llm)
    raise ValueError(f"no responder for engine {engine!r}")


def trim_to_sentence(text: str) -> str | None:
    """A reply cut by the cap → its text up to the last complete sentence; None when no sentence is complete."""
    ends = list(SENTENCE_END.finditer(text))
    if not ends:
        return None
    kept = text[:ends[-1].end()].strip()
    return kept or None
