"""The roster (v4.1): the members of a simulation, read from the registry and their TOMLs.

Pure loading — no network, no env. The agents (who is in the room, who may be answered, how they are addressed)
and the panel (what each card shows) read the same file through this one parser. Every image ships the same
TOMLs, so every agent sees the same roster: shared input, never shared state.
Run `python -m agents.roster` to list the agents of every simulation (scripts/run-agent.sh uses it).
"""

from __future__ import annotations

import logging
import math
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from agents.registry import REGISTRY_PATH, RegistryError, load_registry

AGENTS_DIR = Path("agents")
log = logging.getLogger("agent.roster")

# the type sets the default capabilities
CAPABILITIES = ("canon", "life", "summary", "chronicle", "plans", "today", "world", "mood", "pastlife", "nudge",
                "news", "digest", "transcribe", "voice", "private", "telegram", "recall", "facts",
                "emotion", "events", "thoughts", "fallback", "photos", "videos", "talk",
                "photos_fal",  # v6.5: the owner's switch of her photos to fal (Seedream, the checker off)
                "initiative",  # v8.3: a bridge's own line in the room, when Lumi offers one
                "stamps",  # v9.1: a time — its age and its date — on every memory and plan in her prompt
                "checklist",  # v9.2: her checklist — what she plans herself and what came of it
                "gm")  # v10.2: the game master on the Stage — Claude runs a play
TYPES: dict[str, frozenset[str]] = {
    # a human persona: the full memory stack, no horoscope — v5.10: a person's TOML may switch `mood` on (Кіра)
    "persona": frozenset({"canon", "life", "summary", "chronicle", "plans", "today", "world", "voice"}),
    # v4.2 — a creature (the cat): canon, a life story and the world, a daily horoscope; no memories, no plans;
    # v4.3 — his fixed past-life theses (`pastlife`) and the only initiative in the room (`nudge`)
    "creature": frozenset({"canon", "life", "world", "mood", "pastlife", "nudge", "voice"}),
    # v4.4 — an assistant (Claude, as itself): no canon, no life, no memory — a short brief in code;
    # v4.5 — news he brings himself after a quiet stretch (`news`)
    "assistant": frozenset({"news", "voice"}),  # v5.3: every speaker may answer in its own voice (`voice`)
    # v5.1 — a herald (Hermes): no turns, never a word of his own in the room; he reads it and digests it for the owner
    # in his own room (`digest`); his canon is his own file only. v5.2 — he hears the owner's voice (`transcribe`):
    # his transcript in the room is the owner's line for every speaker
    "herald": frozenset({"canon", "digest", "transcribe"}),
    # v8.1 — a bridge (Лілі): another agent's own mind behind an API (Lumi's `agora` space) — no canon, no life, no
    # memory and no voice of ours; she hears the room and answers when named, through `agents/bridge.py`;
    # v8.3 — she may open a line herself when Lumi offers one (`initiative`), under the room's rules;
    # v10.2 — her TOML may give her a voice (`voice`): Lumi's own voice of her, on the Stage alone
    "bridge": frozenset({"initiative"}),
}
CREATURE_ONLY = frozenset({"pastlife", "nudge"})  # v4.3: no persona remembers a past life or speaks first
ASSISTANT_ONLY = frozenset({"news", "gm"})         # v4.5: only Claude brings news unasked; v10.2: and runs a play
HERALD_ONLY = frozenset({"digest", "transcribe"})  # v5.1: only the herald digests; v5.2: and transcribes
BRIDGE_ONLY = frozenset({"initiative"})            # v8.3: only a bridge posts Lumi's offers
BRIDGE_MAY = BRIDGE_ONLY | {"voice"}               # v10.2: and her voice — the Stage's alone (the owner, 2026-12-08)
PERSONA_ONLY = frozenset({"private", "telegram", "recall", "facts", "emotion", "events", "thoughts", "fallback",
                          "photos", "videos", "talk", "photos_fal", "stamps", "checklist"})  # v5.6: a private chat with the owner is a person's;
                                                  # no type has it by default — a person's TOML switches it on;
                                                  # v5.7: her own Telegram bot, a second door to that chat; v5.8: an
                                                  # archive of what she sees, recalled before each answer
NEEDS = {"telegram": "private",                    # v5.7: the bot is a door to the private chat, never without it
         "facts": "private",                       # v5.8: facts about the owner surface only alone with him
         "emotion": "voice",                       # v5.9: the tags are for her voice — never without one
         "events": ("life", "today"),              # v5.11: events fall in her life's frame and reach «Сьогодні»
         "thoughts": "recall",                     # v5.12: her thoughts are lines of her archive, recalled as hers
         "fallback": ("private", "recall"),        # v5.14: the backup answers her private chat, its talk marked there
         "photos": "telegram",                     # v5.17: her photos go only through her Telegram bot
         "videos": ("photos", "voice"),            # v5.18: a video starts from her photo; her кружечок is her voice
         "talk": ("private", "recall"),            # v5.20: summaries of her private chat, from her archive
         "photos_fal": "photos",                   # v6.5: the switch moves her photos, never without them
         "checklist": "private"}                   # v9.2: her arrangements with him are made alone with him
INITIATIVES = ("nudge", "news", "initiative")      # who may speak first: one member per initiative (v8.3: a bridge)
SINGLES = (*INITIATIVES, "digest", "transcribe",   # one member per simulation with each of these;
           "gm")                                   # v10.2: one game master — his process alone writes a run
ENGINES = ("gemini", "claude-sdk",  # v4.4: Claude through the Agent SDK, on the subscription only
           "lumi-http")          # v8.1: Lumi's agora space API — a bridge's alone
BRIDGE_MODES = ("mention-only", "ranked")  # v8.1: she answers when named; v8.2 (AGORA-270): under the full rules
# v6.3 (the owner, 2026-11-07: «вона буде вчитись грати на гітарі і час від часу записувати такі відео»): the
# instruments a person may play on video — her TOML's `play`, the marker of her line in `agents/photo.py`
PLAYS = ("guitar",)
MODES = ("ranked", "ambient", "mention-only", "none")  # v5.1: `none` — a herald's, in no turn pool; v6.3: and a
# person's not yet in the room (Устина before v6.4): a member, but no turn and no one addresses her


class RosterError(RuntimeError):
    """A malformed agent TOML or roster."""


@dataclass(frozen=True)
class Member:
    localpart: str            # ada — the TOML's file name and the compose service
    user_id: str              # @ada:agora.lan
    name: str                 # Ада — how the room sees them
    name_forms: tuple[str, ...]  # lowercase forms that address them («ада», «адо», …)
    type: str = "persona"
    engine: str = "gemini"
    capabilities: frozenset[str] = TYPES["persona"]
    mode: str = "ranked"
    weight: float = 1.0
    panel: dict = field(default_factory=dict, compare=False, hash=False)  # [panel] — never part of a prompt
    natal: str = ""  # v4.2: the natal file's path (agents with `mood`)
    memories: str = ""  # v4.3: the past-life theses file's path (agents with `pastlife`)
    voice_spec: str = ""  # v5.9: the palette file's path (agents with `emotion`)
    play: str = ""  # v6.3: the instrument she plays and films herself playing (a person with `videos`; `PLAYS`)

    def can(self, capability: str) -> bool:
        return capability in self.capabilities


def parse_member(localpart: str, data: dict, source: str = "<toml>") -> Member:
    """One agent TOML (already parsed) → a Member; anything malformed is a clear error."""
    for key in ("name", "user_id"):
        if not str(data.get(key, "")).strip():
            raise RosterError(f"{source}: missing '{key}'")
    kind = str(data.get("type", "persona"))
    if kind not in TYPES:
        raise RosterError(f"{source}: unknown type {kind!r} (known: {', '.join(TYPES)})")
    engine = str(data.get("engine", "gemini"))
    if engine not in ENGINES:
        raise RosterError(f"{source}: unknown engine {engine!r} (known: {', '.join(ENGINES)})")
    caps = set(TYPES[kind])
    overrides = data.get("capabilities", {})
    if not isinstance(overrides, dict):
        raise RosterError(f"{source}: [capabilities] must be a table")
    for cap, on in overrides.items():
        if cap not in CAPABILITIES or not isinstance(on, bool):
            raise RosterError(f"{source}: bad capability {cap!r} (true/false of: {', '.join(CAPABILITIES)})")
        (caps.add if on else caps.discard)(cap)
    for cap in sorted(caps & CREATURE_ONLY):
        if kind != "creature":  # the past life and the initiative are the cat's alone (v4.3 review #6)
            raise RosterError(f"{source}: '{cap}' belongs to the creature type only")
    for cap in sorted(caps & ASSISTANT_ONLY):
        if kind != "assistant":
            raise RosterError(f"{source}: '{cap}' belongs to the assistant type only")
    for cap in sorted(caps & HERALD_ONLY):
        if kind != "herald":
            raise RosterError(f"{source}: '{cap}' belongs to the herald type only")
    for cap in sorted(caps & BRIDGE_ONLY):
        if kind != "bridge":
            raise RosterError(f"{source}: '{cap}' belongs to the bridge type only")
    for cap in sorted(caps & PERSONA_ONLY):
        if kind != "persona":
            raise RosterError(f"{source}: '{cap}' belongs to the persona type only")
    if (kind == "bridge") != (engine == "lumi-http"):  # v8.1: the bridge speaks through Lumi alone, and only it
        raise RosterError(f"{source}: a bridge runs on 'lumi-http', and 'lumi-http' belongs to a bridge alone")
    if kind == "bridge" and caps - BRIDGE_MAY:  # v8.1: her memory and mind are Lumi's; v8.3: but `initiative`;
        # v10.2: and `voice` — her lines on the Stage in Lumi's own voice of her
        raise RosterError(f"{source}: a bridge takes no capability but 'initiative' and 'voice', got "
                          f"{', '.join(sorted(caps - BRIDGE_MAY))}")
    for cap, needs in NEEDS.items():
        for needed in (needs if isinstance(needs, tuple) else (needs,)):
            if cap in caps and needed not in caps:
                raise RosterError(f"{source}: '{cap}' needs '{needed}' on the same member")
    turns = data.get("turns", {})
    if not isinstance(turns, dict):
        raise RosterError(f"{source}: [turns] must be a table")
    if kind == "herald" and "turns" in data:  # v5.1: he never takes a turn — nothing to tune
        raise RosterError(f"{source}: a herald takes no turns — drop its [turns] table")
    mode = "none" if kind == "herald" else str(turns.get("mode", "ranked"))
    if mode not in MODES:
        raise RosterError(f"{source}: unknown turn mode {mode!r} (known: {', '.join(MODES)})")
    if kind == "bridge" and mode not in BRIDGE_MODES:
        raise RosterError(f"{source}: a bridge's turn mode is one of {', '.join(BRIDGE_MODES)} (v8.1), got {mode!r}")
    if mode == "none" and kind not in ("herald", "persona"):
        raise RosterError(f"{source}: turn mode 'none' belongs to a herald, or a person not yet in the room")
    weight = turns.get("weight", 1.0)
    if isinstance(weight, bool) or not isinstance(weight, int | float) or not math.isfinite(weight) or weight <= 0:
        raise RosterError(f"{source}: [turns] weight must be a positive finite number")
    name = str(data["name"]).strip()
    forms = data.get("name_forms", [name.lower()])
    if not isinstance(forms, list) or not forms or not all(isinstance(f, str) and f.strip() for f in forms):
        raise RosterError(f"{source}: 'name_forms' must be a non-empty list of strings")
    panel = data.get("panel", {})
    play = str(data.get("play", "")).strip()
    if play and play not in PLAYS:
        raise RosterError(f"{source}: unknown instrument {play!r} for 'play' (known: {', '.join(PLAYS)})")
    if play and (kind != "persona" or "videos" not in caps):
        raise RosterError(f"{source}: 'play' needs 'videos' on a persona")
    return Member(
        localpart=localpart, user_id=str(data["user_id"]).strip(), name=name,
        name_forms=tuple(f.strip().lower() for f in forms), type=kind, engine=engine,
        capabilities=frozenset(caps), mode=mode, weight=float(weight),
        panel=dict(panel) if isinstance(panel, dict) else {},
        natal=str(data.get("natal", "")),
        memories=str(data.get("memories", "")),
        voice_spec=str(data.get("voice_spec", "")),
        play=play,
    )


def load_member(path: Path) -> Member:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RosterError(f"agent config not found: {path}") from exc
    except (OSError, UnicodeDecodeError) as exc:  # a directory, no permission, not UTF-8 (code review #5)
        raise RosterError(f"{path}: unreadable ({type(exc).__name__})") from exc
    except tomllib.TOMLDecodeError as exc:
        raise RosterError(f"{path}: {exc}") from exc
    return parse_member(path.stem, data, str(path))


def load_roster(sim_id: str, registry_path: Path = REGISTRY_PATH, agents_dir: Path = AGENTS_DIR,
                strict_for: str | None = None) -> dict[str, Member]:
    """The simulation's members, in registry order: its `agents` list, then each listed TOML.

    With `strict_for` (an agent loading its own room), only that member's TOML must be valid: a broken *other*
    member is skipped with an error line instead of stopping every agent (v4.1 review #8)."""
    try:
        sim = load_registry(registry_path).get(sim_id)
    except RegistryError as exc:
        raise RosterError(str(exc)) from exc
    if sim is None:
        raise RosterError(f"unknown simulation {sim_id!r}")
    roster: dict[str, Member] = {}
    for name in sim.agents:
        try:
            roster[name] = load_member(agents_dir / f"{name}.toml")
        except RosterError as exc:
            if strict_for is None or name == strict_for:
                raise
            log.error("roster: skipping %s — %s", name, exc)
    for single in SINGLES:  # one member per initiative: two would race on the same silence (v4.3 review #6); one herald
        holders = [n for n, m in roster.items() if m.can(single)]
        if len(holders) > 1:
            what = {"digest": "digest the room", "transcribe": "transcribe the owner",
                    "gm": "run the plays"}.get(single, "start conversations")
            raise RosterError(f"{sim_id}: only one member may {what} with '{single}', got {', '.join(holders)}")
    owners: dict[str, str] = {}  # v5.5: a form that names two members would choose the wrong one
    for name, member in roster.items():
        for form in member.name_forms:
            if owners.setdefault(form, name) != name:
                raise RosterError(f"{sim_id}: the name form {form!r} belongs to both {owners[form]} and {name}")
    return roster


def speakers(members):
    """The members who take part in the talk — every one but a herald (mode `none`, v5.1)."""
    return [m for m in members if m.mode != "none"]


def main() -> None:
    """Print every registry agent's localpart, one per line."""
    try:
        sims = load_registry(REGISTRY_PATH)
    except RegistryError as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(1) from exc
    for sim in sims.values():
        for name in sim.agents:
            print(name)


if __name__ == "__main__":
    main()
