"""v10.1 — the Stage's own state in an agent: its lines, its timeline and its window, apart from Agora's.

Agora keeps the agent's attributes as before (`timeline`, `history`, …); the Stage keeps this. A play's window is the
Stage's lines since the play's start, at most `HISTORY_N`; its timeline is in the turn rules' shape
(`(speaker, ts_ms, event_id, purr)`). No line is ever logged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

KEPT = 2000  # lines kept in RAM: a play of eight actors at the cap is 960, the game master's beside them


@dataclass(frozen=True)
class StageLine:
    speaker: str
    text: str
    ts_ms: int
    event_id: str


@dataclass
class StageRoom:
    lines: list[StageLine] = field(default_factory=list)
    pending: bool = False              # a Stage reply of this agent on its way
    pending_trigger: str | None = None  # the line it answers (R3 at fire time)
    last_sent: str = ""                 # its own last line there (`same_message`)

    def add(self, speaker: str, text: str, ts_ms: int, event_id: str) -> bool:
        """One line, once by its event id; False when it is held already."""
        if event_id and any(line.event_id == event_id for line in self.lines[-200:]):
            return False
        self.lines = [*self.lines, StageLine(speaker, text, int(ts_ms), event_id)][-KEPT:]
        return True

    def since(self, start_ms: int) -> list[StageLine]:
        return [line for line in self.lines if line.ts_ms >= start_ms]

    def window(self, start_ms: int, n: int) -> list[tuple[str, str]]:
        """The play's lines as the talk: `(speaker, text)`, the last `n` since its start."""
        return [(line.speaker, line.text) for line in self.since(start_ms)][-max(n, 1):]

    def timeline(self, start_ms: int) -> list[tuple[str, int, str, bool]]:
        """The play's timeline in the turn rules' shape — a Stage line is never a purr."""
        return [(line.speaker, line.ts_ms, line.event_id, False) for line in self.since(start_ms)]

    def text_of(self, event_id: str) -> str | None:
        return next((line.text for line in reversed(self.lines) if line.event_id == event_id), None)

    def ts_of(self, event_id: str) -> int | None:
        return next((line.ts_ms for line in reversed(self.lines) if line.event_id == event_id), None)

    def speaker_of(self, event_id: str) -> str | None:
        return next((line.speaker for line in reversed(self.lines) if line.event_id == event_id), None)
