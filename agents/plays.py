"""v10.1 — a play on the Stage: the play file, one actor's card, the character names, the checks, and the run state.

A play file is Markdown (radio-theatre.md §The play file):

    # <title>
    Джерела: <the sources>
    Місце: <the place>
    Статус: draft | approved

    ## Ядро
    <the core — Claude's alone>

    ## Персонажі
    - <localpart> → <Name>, <description>; імена: <a>, <b>, <c>

    ## Епізодичні
    Клод: <a minor character>, <another> (<a note>)

    ## Акти
    ### 1. <title> · 6–8
    Мета: … Має статися: …

Only Claude's prompt (v10.2) ever holds `## Ядро` and `## Акти`; an actor's holds its own card alone (`actor_card`).
The plays written in advance live in the private canon (`agents/canon/plays/<id>.md`), Hermes's in `state/plays/` from
v10.5. The run state `state/plays/<id>.run.json` is written by Claude's process alone (v10.2) and read here. Pure but
for the small file readers; nothing of a play or a run is ever logged but its id and counts.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

log = logging.getLogger("agent.plays")

STATUSES = ("draft", "approved")
RUN_STATUSES = ("running", "done", "stopped")
CANON_PLAYS = Path("agents/canon/plays")  # the plays written in advance (private canon, read-only on the host)
STATE_PLAYS = Path("state/plays")         # the run states, and Hermes's plays from v10.5

_TITLE_RE = re.compile(r"^#\s+(.+?)\s*$")
_FIELD_RE = re.compile(r"^(Джерела|Місце|Статус):\s*(.*?)\s*$")
_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")
_ROLE_RE = re.compile(r"^[-*]\s*([a-z][a-z0-9_.-]*)\s*(?:→|->)\s*(.+?)\s*;\s*імена\s*:\s*(.*?)\s*$")
_ACT_RE = re.compile(r"^###\s+(\d+)\.\s*(.+?)\s*·\s*(\d+)\s*[–-]\s*(\d+)\s*$")
_MINORS_RE = re.compile(r"^(?:Клод|Claude)\s*:\s*(.*?)\s*$", re.IGNORECASE)
_NOTE_RE = re.compile(r"\s*\([^)]*\)")
SECTIONS = ("Ядро", "Персонажі", "Епізодичні", "Акти")
REQUIRED = ("Ядро", "Персонажі", "Акти")

# v10.1 (AGORA-292) — a play is remembered as a play, never as a fact of life
STAGE_MARK = "у виставі"  # how the session and its summary tell a Stage line apart, as `PRIVATE_MARK` the private chat's
PLAY_FRAME = ("Рядки з позначкою «у виставі» і записи про радіовиставу — це ролі в радіовиставі-імпровізації "
              "театрального гуртка Агори, а не події життя: згадуй їх лише як виставу («у виставі я…», «мій "
              "персонаж…»), ніколи як те, що сталося насправді.")
PLAY_SUMMARY_WORDS = 120


class PlayError(ValueError):
    """A malformed play file — refused with its reason."""


@dataclass(frozen=True)
class Role:
    localpart: str              # the actor
    name: str                   # the character's name
    description: str            # the rest of the card
    names: tuple[str, ...]      # the character's name forms, lower-case

    @property
    def card(self) -> str:
        return f"{self.name}, {self.description}" if self.description else self.name


@dataclass(frozen=True)
class Act:
    n: int
    title: str
    low: int
    high: int
    body: str


@dataclass(frozen=True)
class Play:
    id: str
    title: str
    sources: str
    place: str
    status: str
    core: str
    cast: tuple[Role, ...]
    minors: tuple[str, ...]     # Claude's minor characters, lower-case, their notes cut
    acts: tuple[Act, ...]

    def role(self, localpart: str) -> Role | None:
        return next((r for r in self.cast if r.localpart == localpart), None)

    @property
    def actors(self) -> tuple[str, ...]:
        return tuple(r.localpart for r in self.cast)


@dataclass(frozen=True)
class Run:
    play: str
    status: str
    act: int = 0
    started_ms: int = 0
    ended_ms: int | None = None
    lines: int = 0


def _forms(raw: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(f.strip().lower() for f in raw.split(",") if f.strip()))


def parse_play(text: str, play_id: str = "") -> Play:
    """The play file's parts; a malformed file raises `PlayError` with its reason."""
    title, fields, sections, current = "", {}, {name: [] for name in SECTIONS}, None
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        if current is None and not title and (m := _TITLE_RE.match(line)):
            title = m.group(1)
            continue
        if (m := _SECTION_RE.match(line)) and not line.startswith("###"):
            name = m.group(1)
            if name not in SECTIONS:
                raise PlayError("an unknown section")  # never its heading: the play is private (code review v10.1 #5)
            current = name
            continue
        if current is None:
            if m := _FIELD_RE.match(line):
                fields[m.group(1)] = m.group(2)
            continue
        sections[current].append(line)
    if not title:
        raise PlayError("no title")
    status = fields.get("Статус", "")
    if status not in STATUSES:
        raise PlayError("an unknown status" if status else "no status")
    for name in REQUIRED:
        if not "\n".join(sections[name]).strip():
            raise PlayError(f"a missing section: {name}")
    cast: list[Role] = []
    for line in sections["Персонажі"]:
        if not line.strip():
            continue
        m = _ROLE_RE.match(line.strip())
        if not m:
            raise PlayError("a role line not of the form '- <actor> → <Name>, <description>; імена: …'")
        localpart, card, names = m.groups()
        name, _, description = card.partition(",")
        if any(r.localpart == localpart for r in cast):
            raise PlayError(f"an actor with two roles: {localpart}")
        cast.append(Role(localpart, name.strip(), description.strip(), _forms(names)))
    if not cast:
        raise PlayError("no actor")
    minors: list[str] = []
    for line in sections["Епізодичні"]:
        if m := _MINORS_RE.match(line.strip()):
            minors += [n for n in _forms(_NOTE_RE.sub("", m.group(1)))]
    heads: list[tuple[int, str, int, int, list[str]]] = []
    for line in sections["Акти"]:
        if line.startswith("###"):
            m = _ACT_RE.match(line)
            if not m:
                raise PlayError("an act heading not of the form '### N. <title> · lo–hi'")
            n, act_title, low, high = m.groups()
            if int(low) > int(high):
                raise PlayError(f"act {n}: its budget runs backwards")
            heads.append((int(n), act_title, int(low), int(high), []))
        elif heads:
            heads[-1][4].append(line)
        elif line.strip():
            raise PlayError("text before the first act")
    if not heads:
        raise PlayError("no act")
    acts = tuple(Act(n, t, low, high, "\n".join(body).strip()) for n, t, low, high, body in heads)
    return Play(play_id, title, fields.get("Джерела", ""), fields.get("Місце", ""), status,
                "\n".join(sections["Ядро"]).strip(), tuple(cast), tuple(dict.fromkeys(minors)), acts)


def actor_card(play: Play, localpart: str) -> str | None:
    """That actor's own line of `## Персонажі` alone — its character's name and description; None: not in the cast.
    Never the core, the acts, the sources or another actor's line."""
    role = play.role(localpart)
    return role.card if role is not None else None


def stage_names(play: Play) -> dict[str, tuple[str, ...]]:
    """Each actor's character name forms (lower-case, as `Member.name_forms`) — they name it on the Stage alone."""
    return {r.localpart: r.names for r in play.cast}


def stage_label(name: str) -> str:
    """«Ада (у виставі)» — a Stage line's speaker in the session and its summary."""
    return f"{name} ({STAGE_MARK})"


def frames_play(text: str | None) -> bool:
    """Whether a text (a session, a day's journal) holds a play's lines or entries — its request then carries
    `PLAY_FRAME`."""
    return bool(text) and (STAGE_MARK in text or "радіовистав" in text.lower())


def _part_of_day(when: datetime) -> str:
    h = when.hour
    return "Зранку" if 5 <= h < 12 else "Вдень" if 12 <= h < 18 else "Увечері" if h >= 18 else "Вночі"


def play_journal_line(play: Play, localpart: str, when: datetime) -> str | None:
    """The day's fact of a play for an actor's journal, with no verb that needs its gender: «Увечері грали радіовиставу
    «<назва>», у мене була роль: <Ім'я>, <опис>.» None: not in the cast."""
    card = actor_card(play, localpart)
    if card is None:
        return None
    return f"{_part_of_day(when)} грали радіовиставу «{play.title}», у мене була роль: {card}."


def play_summary_request(name: str, canon: str, play: Play, localpart: str, lines: list[tuple[str, str]],
                         max_words: int = PLAY_SUMMARY_WORDS) -> tuple[str, str] | None:
    """(system, contents) of an actor's note on a play it played (kind `play_summary`): its own card alone — never the
    sources, the core, the acts or another's card —, the play's lines as they were said, every sentence framed as the
    play. None: not in the cast."""
    card = actor_card(play, localpart)
    if card is None:
        return None
    system = (f"{canon}\n\nТи — {name}. У театральному гуртку Агори ти грав(-ла) роль у радіовиставі-імпровізації "
              f"«{play.title}»: {card}. Запиши для себе коротку нотатку про цю виставу — від першої особи, не більше "
              f"{max_words} слів: як вона називалася, кого ти грав(-ла), що твій персонаж казав і робив, що з ним "
              "сталося і чим закінчилася вистава. Кожне речення — як про виставу («у виставі я…», «мій персонаж…»): "
              "це роль, а не твоє життя. Лише сама нотатка, без вступу.")
    return system, "Репліки вистави:\n" + "\n".join(f"{who}: {text}" for who, text in lines)


def play_cap(play: Play, actor_lines: int) -> int:
    """The play's cap: each actor's cap (`PLAY_ACTOR_LINES`) times its actors."""
    return max(actor_lines, 0) * len(play.cast)


def check_play(play: Play, actor_lines: int) -> list[str]:
    """The play's problems, none when it is fine to run: every actor a part (a description and name forms), no name
    form shared by two actors or with a minor character, the acts numbered in order, the act budgets within the cap."""
    problems: list[str] = []
    owner: dict[str, str] = {}
    for role in play.cast:
        if not role.description:
            problems.append(f"{role.localpart}: the role has no description")
        if not role.names:
            problems.append(f"{role.localpart}: the role has no name forms")
        for form in role.names:
            if form in owner and owner[form] != role.localpart:
                problems.append(f"a name form of two actors: {owner[form]}, {role.localpart}")
            owner.setdefault(form, role.localpart)
            if form in play.minors:
                problems.append(f"{role.localpart}: a name form of a minor character too")
    if [a.n for a in play.acts] != list(range(1, len(play.acts) + 1)):
        problems.append("the acts are not numbered 1, 2, 3, …")
    planned = sum(a.high for a in play.acts)
    if planned > play_cap(play, actor_lines):
        problems.append(f"the acts plan {planned} lines, over the play's cap of {play_cap(play, actor_lines)}")
    return problems


# --- the run state (written by Claude's process from v10.2; read by every agent) -------------------------------------
def load_run(path: Path) -> Run | None:
    """A run state; a missing or broken file is no run."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    play, status = raw.get("play"), raw.get("status")
    if not isinstance(play, str) or not play or status not in RUN_STATUSES:
        return None

    def num(key: str, default: int | None) -> int | None:
        value = raw.get(key)
        return value if isinstance(value, int) and not isinstance(value, bool) else default

    return Run(play, status, num("act", 0) or 0, num("started_ms", 0) or 0, num("ended_ms", None),
               num("lines", 0) or 0)


_PARSED: dict[Path, tuple[int, Play | None]] = {}


def load_play(play_id: str, canon_dir: Path = CANON_PLAYS, state_dir: Path = STATE_PLAYS) -> Play | None:
    """A play by its id: the canon's (written in advance) first, then `state/plays/` (Hermes's, v10.5); parsed once
    per file version. A missing or malformed file is no play, logged by its id alone."""
    for folder in (canon_dir, state_dir):
        path = folder / f"{play_id}.md"
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            continue
        cached = _PARSED.get(path)
        if cached is not None and cached[0] == mtime:
            return cached[1]
        try:
            play: Play | None = parse_play(path.read_text(encoding="utf-8"), play_id)
        except (OSError, PlayError) as exc:
            log.warning("play: %s cannot be read (%s)", play_id, exc if isinstance(exc, PlayError) else
                        type(exc).__name__)
            play = None
        _PARSED[path] = (mtime, play)
        return play
    return None


def finished_runs(state_dir: Path = STATE_PLAYS) -> list[Run]:
    """The runs that left `running` (`done`, `stopped`), oldest first — each actor remembers each once."""
    try:
        paths = sorted(state_dir.glob("*.run.json"))
    except OSError:
        return []
    runs = [run for run in (load_run(p) for p in paths) if run is not None and run.status != "running"]
    return sorted(runs, key=lambda r: (r.started_ms, r.play))


def running_play(state_dir: Path = STATE_PLAYS, canon_dir: Path = CANON_PLAYS) -> tuple[Run, Play] | None:
    """The play that runs now: the newest run state whose status is `running`, with its play file. None: no play —
    also when the running play's file is missing or malformed."""
    try:
        paths = sorted(state_dir.glob("*.run.json"))
    except OSError:
        return None
    runs = [run for run in (load_run(p) for p in paths) if run is not None and run.status == "running"]
    if not runs:
        return None
    run = max(runs, key=lambda r: (r.started_ms, r.play))
    play = load_play(run.play, canon_dir, state_dir)
    return (run, play) if play is not None else None
