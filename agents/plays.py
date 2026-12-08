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
v10.5. A run's state, one file per run — `state/plays/<play>-<started_ms>.run.json` (v10.2; v10.1's `<id>.run.json`
still reads) — is written by Claude's process alone (`save_run`) and read by every agent. v10.2 also holds the game
master's pure parts here: the start and stop words, the cast line, his hidden lines (`stage_marks`) and the latest
approved play. Pure but for the small file readers and `save_run`; nothing of a play or a run is ever logged but its id
and counts.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, replace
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
    acts: tuple[tuple[int, int], ...] = ()       # v10.2: (n, ts_ms) — when each act began
    mutations: tuple[tuple[int, str], ...] = ()  # v10.2: (ts_ms, text) — the game master's changes of the plot
    legacy: bool = False                         # v10.1's `<id>.run.json`: its key is the play's id alone

    @property
    def key(self) -> str:
        """A run's identity (code review v10.1 #6): `<play>@<started_ms>`, so the same play performed twice is two
        runs; v10.1's file keeps the bare play id it was remembered by."""
        return self.play if self.legacy else f"{self.play}@{self.started_ms}"

    @property
    def act_started_ms(self) -> int:
        """When the current act began: its entry in `acts`, else the run's start."""
        return next((ts for n, ts in reversed(self.acts) if n == self.act), self.started_ms)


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


def play_text(play: Play, names: dict[str, str]) -> str:
    """v10.2 — the play whole, as the game master's prompt holds it: the title, the sources, the place, the core, the
    cast with who plays whom (`names`: localpart → the name the room knows), his minor characters and the acts with
    their budgets and goals. Never in an actor's prompt."""
    cast = "\n".join(f"- {r.card} — грає {names.get(r.localpart, r.localpart)} (звертання: {', '.join(r.names)})"
                     for r in play.cast)
    acts = "\n".join(f"Акт {a.n}. {a.title} — {a.low}–{a.high} реплік учасників.\n{a.body}".rstrip()
                     for a in play.acts)
    parts = [f"«{play.title}»", f"Джерела: {play.sources}" if play.sources else "",
             f"Місце: {play.place}" if play.place else "", f"Ядро (знаєш лише ти):\n{play.core}",
             f"Персонажі:\n{cast}", f"Епізодичні персонажі (їх граєш ти): {', '.join(play.minors)}" if play.minors
             else "Епізодичних персонажів немає.", f"Акти:\n{acts}"]
    return "\n\n".join(p for p in parts if p)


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


# --- the run state (written by Claude's process alone from v10.2; read by every agent) --------------------------------
RUN_SUFFIX = ".run.json"


def run_path(state_dir: Path, run: Run) -> Path:
    """A run's own file: `<play>-<started_ms>.run.json` (v10.2), or v10.1's `<play>.run.json` it was read from."""
    return state_dir / (f"{run.play}{RUN_SUFFIX}" if run.legacy else f"{run.play}-{run.started_ms}{RUN_SUFFIX}")


def load_run(path: Path) -> Run | None:
    """A run state; a missing or broken file is no run. v10.1's shape (no `acts`, no `mutations`) still reads."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    play, status = raw.get("play"), raw.get("status")
    if not isinstance(play, str) or not play or status not in RUN_STATUSES:
        return None

    def num(value, default: int | None) -> int | None:
        return value if isinstance(value, int) and not isinstance(value, bool) else default

    acts = tuple((num(a.get("n"), 0) or 0, num(a.get("ts"), 0) or 0) for a in raw.get("acts") or ()
                 if isinstance(a, dict) and num(a.get("n"), None))
    mutations = tuple((num(m.get("ts"), 0) or 0, m["text"]) for m in raw.get("mutations") or ()
                      if isinstance(m, dict) and isinstance(m.get("text"), str) and m["text"].strip())
    return Run(play, status, num(raw.get("act"), 0) or 0, num(raw.get("started_ms"), 0) or 0,
               num(raw.get("ended_ms"), None), num(raw.get("lines"), 0) or 0, acts, mutations,
               legacy=path.name == f"{play}{RUN_SUFFIX}")


def save_run(state_dir: Path, run: Run) -> Path:
    """The run state, atomically (0600) — by Claude's process alone; its file by its identity (`run_path`)."""
    from agents.settings import save_json  # the one atomic writer; settings never imports plays
    path = run_path(state_dir, run)
    save_json(path, {"play": run.play, "status": run.status, "act": run.act, "started_ms": run.started_ms,
                     "ended_ms": run.ended_ms, "lines": run.lines,
                     "acts": [{"n": n, "ts": ts} for n, ts in run.acts],
                     "mutations": [{"ts": ts, "text": text} for ts, text in run.mutations]})
    return path


def start_run(play_id: str, now_ms: int) -> Run:
    """A new run of a play: `running`, in its first act from the owner's start."""
    return Run(play_id, "running", 1, int(now_ms), acts=((1, int(now_ms)),))


def end_run(run: Run, status: str, now_ms: int, lines: int | None = None) -> Run:
    """The run over: `done` (its end, or the cap) or `stopped` (the owner's «Стоп», the breaker). A run already over
    stays as it was."""
    if status not in ("done", "stopped"):
        raise ValueError(f"a run ends done or stopped, not {status!r}")
    if run.status != "running":
        return run
    return replace(run, status=status, ended_ms=int(now_ms), lines=run.lines if lines is None else max(lines, 0))


def apply_marks(run: Run, marks: list[tuple[str, object]], now_ms: int, lines: int | None = None,
                last_act: int | None = None) -> Run:
    """The game master's hidden lines on his run, in their order: («act», N) moves to act N — forward only; one
    already played or this one is nothing, and (code review v10.2 #1) one past `last_act`, the play's last, too —,
    («mutation», text) is kept with its time, («end», None) ends it `done`. A run already over takes none."""
    for kind, value in marks:
        if run.status != "running":
            break
        if kind == "act" and isinstance(value, int) and value > run.act and (last_act is None or value <= last_act):
            run = replace(run, act=value, acts=(*run.acts, (value, int(now_ms))))
        elif kind == "mutation" and isinstance(value, str) and value.strip():
            run = replace(run, mutations=(*run.mutations, (int(now_ms), value.strip())))
        elif kind == "end":
            run = end_run(run, "done", now_ms, lines)
    return run


def settle_run(run: Run, marks: list[tuple[str, object]], reason: str, play: Play, now_ms: int,
               lines: int | None = None) -> Run:
    """After one move of the game master: his hidden lines (`apply_marks`, no act past the play's last), then what
    the code guarantees, his mark or not (code review v10.2 #1) — at `cap` the run ends `done`; at an act's `budget`
    an act he did not move moves to the next, and in the last act the run ends `done`. So the play's shape never
    hangs on a line the model forgot."""
    last = len(play.acts)
    moved = apply_marks(run, marks, now_ms, lines, last_act=last)
    if moved.status != "running":
        return moved
    if reason == "cap":
        return end_run(moved, "done", now_ms, lines)
    if reason == "budget" and moved.act == run.act:
        if run.act >= last:
            return end_run(moved, "done", now_ms, lines)
        return apply_marks(moved, [("act", run.act + 1)], now_ms, lines, last_act=last)
    return moved


_PARSED: dict[Path, tuple[int, Play | None]] = {}


def _read_play(path: Path, play_id: str) -> tuple[int, Play | None] | None:
    """(mtime, play) of one play file, parsed once per file version; None: no such file. A malformed one is no play,
    logged by its id alone."""
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return None
    cached = _PARSED.get(path)
    if cached is not None and cached[0] == mtime:
        return cached
    try:
        play: Play | None = parse_play(path.read_text(encoding="utf-8"), play_id)
    except (OSError, PlayError) as exc:
        log.warning("play: %s cannot be read (%s)", play_id, exc if isinstance(exc, PlayError) else
                    type(exc).__name__)
        play = None
    _PARSED[path] = (mtime, play)
    return _PARSED[path]


def load_play(play_id: str, canon_dir: Path = CANON_PLAYS, state_dir: Path = STATE_PLAYS) -> Play | None:
    """A play by its id: the canon's (written in advance) first, then `state/plays/` (Hermes's, v10.5); parsed once
    per file version. A missing or malformed file is no play, logged by its id alone."""
    for folder in (canon_dir, state_dir):
        got = _read_play(folder / f"{play_id}.md", play_id)
        if got is not None:
            return got[1]
    return None


def latest_approved(canon_dir: Path = CANON_PLAYS, state_dir: Path = STATE_PLAYS) -> Play | None:
    """v10.2 — the play «Завіса!» opens: the newest `approved` play by its file's time, of the canon's and
    `state/plays/`'s (the canon's wins an id both hold). A malformed file is skipped, logged by its id alone."""
    best: tuple[int, str, Play] | None = None
    seen: set[str] = set()
    for folder in (canon_dir, state_dir):
        try:
            paths = sorted(folder.glob("*.md"))
        except OSError:
            continue
        for path in paths:
            if path.stem in seen:
                continue
            seen.add(path.stem)
            got = _read_play(path, path.stem)
            if got is None or got[1] is None or got[1].status != "approved":
                continue
            if best is None or (got[0], path.stem) > best[:2]:
                best = (got[0], path.stem, got[1])
    return best[2] if best else None


def _runs(state_dir: Path) -> list[Run]:
    try:
        paths = sorted(state_dir.glob(f"*{RUN_SUFFIX}"))
    except OSError:
        return []
    return [run for run in (load_run(p) for p in paths) if run is not None]


def finished_runs(state_dir: Path = STATE_PLAYS) -> list[Run]:
    """The runs that left `running` (`done`, `stopped`), oldest first — each actor remembers each once, by its key."""
    runs = [run for run in _runs(state_dir) if run.status != "running"]
    return sorted(runs, key=lambda r: (r.started_ms, r.play))


def running_play(state_dir: Path = STATE_PLAYS, canon_dir: Path = CANON_PLAYS) -> tuple[Run, Play] | None:
    """The play that runs now: the newest run state whose status is `running`, with its play file. None: no play —
    also when the running play's file is missing or malformed."""
    runs = [run for run in _runs(state_dir) if run.status == "running"]
    if not runs:
        return None
    run = max(runs, key=lambda r: (r.started_ms, r.play))
    play = load_play(run.play, canon_dir, state_dir)
    return (run, play) if play is not None else None


# --- v10.2: the game master's words, pure ---------------------------------------------------------------------------
START_WORDS = frozenset({"завіса", "починаймо"})  # the owner's start in the Stage
STOP_WORDS = frozenset({"стоп"})                   # and his stop
CAST_PREFIX = "Дійові особи і виконавці:"          # the opening's cast line — it chooses no actor
_WORDS_RE = re.compile(r"\w+")


def _only(text: str, words: frozenset[str]) -> bool:
    found = _WORDS_RE.findall((text or "").lower())
    return bool(found) and all(w in words for w in found)


def is_start(text: str) -> bool:
    """A line of start words alone («Завіса!», «Починаймо!»), punctuation and case aside."""
    return _only(text, START_WORDS)


def is_stop(text: str) -> bool:
    """A line of «стоп» alone («Стоп!»), punctuation and case aside."""
    return _only(text, STOP_WORDS)


def cast_line(play: Play, names: dict[str, str]) -> str:
    """The opening names the cast openly, in its order — so Лілі learns her character from the room: «Дійові особи і
    виконавці: Соломія — Ада; Остап — Бруно.» `names`: localpart → the name the room knows."""
    parts = [f"{r.name} — {names.get(r.localpart, r.localpart)}" for r in play.cast]
    return f"{CAST_PREFIX} {'; '.join(parts)}."


# his hidden lines, each on a line of its own, in any case; a decoration of markdown or quotes around one is no text
_MARK_EDGE = " \t*_#«»\"'`[]"
_ACT_MARK_RE = re.compile(r"^акт\s+(\d{1,2})\s*[.!:]?$", re.IGNORECASE)
_MUTATION_MARK_RE = re.compile(r"^мутація\s*[:：—–-]\s*(.+)$", re.IGNORECASE)
_END_MARK_RE = re.compile(r"^кінець\s*[.!]?$", re.IGNORECASE)


def stage_marks(text: str) -> tuple[str, list[tuple[str, object]]]:
    """The game master's message → (what the room hears, his hidden lines in order): «АКТ N» → («act», N), «МУТАЦІЯ:
    …» → («mutation», text), «КІНЕЦЬ» → («end», None). Each mark's line is taken out wherever it stands; the rest
    keeps its order. A message of marks alone is ""."""
    kept: list[str] = []
    marks: list[tuple[str, object]] = []
    for line in (text or "").splitlines():
        bare = line.strip().strip(_MARK_EDGE).strip()
        if m := _ACT_MARK_RE.match(bare):
            marks.append(("act", int(m.group(1))))
        elif m := _MUTATION_MARK_RE.match(bare):
            marks.append(("mutation", m.group(1).strip().strip(_MARK_EDGE).strip()))
        elif _END_MARK_RE.match(bare):
            marks.append(("end", None))
        else:
            kept.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip(), marks
