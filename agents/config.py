"""Agent configuration: the per-agent TOML plus the shared .env.

Pure loading only — no network. The password comes from <NAME>_PASSWORD in the
environment, where <NAME> is the user_id localpart upper-cased (ada -> ADA_PASSWORD).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from agents.life import LifeError, LifeStory, parse_life
from agents.pastlife import ThesesError, parse_theses
from agents.place import Place, PlaceError, check_story, parse_places
from agents.registry import REGISTRY_PATH, RegistryError, load_registry
from agents.roster import TYPES, RosterError, parse_member
from agents.style import FILLERS_EACH_MAX


class ConfigError(RuntimeError):
    """A missing or malformed configuration value."""


COMMON_CANON = Path("agents/canon/common.md")


@dataclass(frozen=True)
class AgentConfig:
    name: str
    user_id: str
    canon: str  # common + personal canon text, loaded once at startup
    homeserver: str
    room_id: str
    owner: str
    password: str
    life: LifeStory | None = None  # the life story (v2.2); optional only for tests
    simulation: str = "agora"  # the registry entry it joins (v3.3)
    type: str = "persona"  # the agent type (v4.1); it sets the capabilities
    engine: str = "gemini"
    capabilities: frozenset[str] = TYPES["persona"]
    natal: str = ""  # v4.2: the natal text (Lumi's natal.md format) for an agent with the `mood` capability
    theses: tuple = ()  # v4.3: the past-life theses (agents.pastlife.Thesis) for an agent with `pastlife`
    voice_spec: str = ""  # v5.9: the palette of tags verified on her voice, for an agent with `emotion`
    reading: str = ""  # v5.12: what she reads and how she sees the news, for an agent with `thoughts` (private canon)
    # v5.22 (the owner, 2026-11-02: «окрему коротку версію лише для приватного промпту»): a shorter life story,
    # the private chat's prompt only (private canon); None: the whole story there too
    life_private: LifeStory | None = None
    # v5.22 (the owner, 2026-11-02: «чи можна скоротити ще канон?» — «роби»): her whole canon for the private chat's
    # prompt only, in place of common + personal (private canon); "": the same canon there too
    canon_private: str = ""
    canon_backup: str = ""  # v5.26: her canon for the backup's prompt only (`canon_backup`), never Gemini's
    # v5.27 (the owner, 2026-11-07: Кіра moves to Chile): her places (`[places.<key>]`) and her nights' place
    # (`[places] night`); her moves and nights are her life story's. None: she is where `LOCATION` and `TIMEZONE` say
    places: dict[str, Place] | None = None
    night_place: str | None = None
    play: str = ""  # v6.3: the instrument she films herself playing (`play`, a person with `videos`); "": none
    # v6.5.1 (the owner, 2026-11-10: Устина «дуже приторно солодка», «додай їй більше слів паразитів», «хай не
    # починається на "ой"»): her own words of live speech for the style line (`fillers`; (): `style.FILLERS`), the
    # words no line of hers opens with (`never_open`, cut in code), and `private_lead` — alone with him she leads as
    # much as he does: her brief says «as you feel», not «тепло», and she may change their topic herself
    fillers: tuple[str, ...] = ()
    never_open: tuple[str, ...] = ()
    private_lead: bool = False
    # v8.3.1 (the owner, 2026-11-17: Устина «зараз літературна»): above 0, every private answer weaves in at least that
    # many of her words of live speech and keeps her talk spoken (`style.woven`); 0: now and then, as before
    fillers_each: int = 0
    # v8.3.3 (the owner, 2026-11-17: «всі слова що можна замінити на сленг міняй на сленг»): every private answer asks
    # her slang wherever it fits and feelings said plainly, never the turns that correct herself (`style.SLANG`)
    slang: bool = False
    # v8.3.4 (the owner, 2026-11-17: «давай 50% щоб був сленг» — «Половина запропонованих — айтішні»): her IT words;
    # with `fillers_each`, half the words each answer offers come from them (`style.woven`)
    fillers_it: tuple[str, ...] = ()
    # v8.3.6 (the owner, 2026-11-17: «вона далі використовує ваще, але це було забрати»): the words she never says,
    # each with the word said instead (`swap`, swapped in code before her history, `logic.swap_words`)
    swap: tuple[tuple[str, str], ...] = ()
    # v10.1 — the Stage, Agora's second room (`[agora.endpoints] stage`, `STAGE_ROOM_ID`); "": no Stage, every Stage
    # path off
    stage_room_id: str = ""

    def can(self, capability: str) -> bool:
        return capability in self.capabilities

    @property
    def localpart(self) -> str:
        return self.user_id.split(":", 1)[0].lstrip("@")

    @property
    def state_file(self) -> Path:
        return Path("state") / f"{self.localpart}.json"

    @property
    def memory_file(self) -> Path:
        return Path("state") / f"{self.localpart}.memory.md"

    @property
    def lock_file(self) -> Path:
        return Path("state") / f"{self.localpart}.lock"


def _require(env: dict[str, str], key: str) -> str:
    value = env.get(key, "").strip()
    if not value:
        raise ConfigError(f"missing {key} (set it in .env)")
    return value


def load_canon(*paths: Path) -> str:
    """Common + personal canon (or a herald's own file alone); a missing or empty file refuses to start."""
    parts = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8").strip()
        except FileNotFoundError as exc:
            raise ConfigError(f"canon not found: {path}") from exc
        if not text:
            raise ConfigError(f"canon is empty: {path}")
        parts.append(text)
    return "\n\n".join(parts)


def _words(data: dict, key: str, source: Path) -> tuple[str, ...]:
    """v6.5.1 — a TOML list of words (`fillers`, `never_open`): absent, (); else a list of non-empty strings, each
    once, as written (stripped)."""
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(w, str) and w.strip() for w in value):
        raise ConfigError(f"{source}: '{key}' must be a list of non-empty strings")
    return tuple(dict.fromkeys(w.strip() for w in value))


def load_config(toml_path: str | Path, env: dict[str, str] | None = None,
                registry_path: Path = REGISTRY_PATH) -> AgentConfig:
    """Load the agent TOML and the shared env; connection settings resolve through the simulation registry
    (v3.3). `env` and the registry path are injectable for tests."""
    toml_path = Path(toml_path)
    try:
        data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"agent config not found: {toml_path}") from exc
    try:
        member = parse_member(toml_path.stem, data, str(toml_path))
    except RosterError as exc:
        raise ConfigError(str(exc)) from exc
    # canon and life are required only when the agent's type has them (a persona has both)
    required = [k for k in ("name", "user_id", "canon", "life", "simulation") if k not in ("canon", "life") or member.can(k)]
    if member.can("mood") or member.can("photos_fal"):  # v6.5: her age on fal comes from her chart
        required.append("natal")
    if member.can("pastlife"):
        required.append("memories")
    if member.can("emotion"):
        required.append("voice_spec")
    if member.can("thoughts"):
        required.append("reading")
    for key in required:
        if not str(data.get(key, "")).strip():
            raise ConfigError(f"{toml_path}: missing '{key}'")
    fillers, never_open = _words(data, "fillers", toml_path), _words(data, "never_open", toml_path)
    private_lead = data.get("private_lead", False)
    if not isinstance(private_lead, bool):
        raise ConfigError(f"{toml_path}: 'private_lead' must be true or false")
    fillers_each = data.get("fillers_each", 0)
    if isinstance(fillers_each, bool) or not isinstance(fillers_each, int) or not 0 <= fillers_each <= FILLERS_EACH_MAX:
        raise ConfigError(f"{toml_path}: 'fillers_each' must be a whole number from 0 to {FILLERS_EACH_MAX}")
    if fillers_each and not fillers:  # the shared FILLERS hold «ой», «ммм», «ніби» — never words she must say
        raise ConfigError(f"{toml_path}: 'fillers_each' needs her own 'fillers'")
    fillers_it = _words(data, "fillers_it", toml_path)
    if fillers_it and not fillers_each:
        raise ConfigError(f"{toml_path}: 'fillers_it' needs 'fillers_each'")
    if set(fillers_it) & set(fillers):
        raise ConfigError(f"{toml_path}: 'fillers_it' and 'fillers' must not share a word")
    swap_table = data.get("swap", {})
    if not isinstance(swap_table, dict) or not all(
            isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() for k, v in swap_table.items()):
        raise ConfigError(f"{toml_path}: 'swap' must be a table of words, each with the non-empty word said instead")
    swap = tuple((k.strip(), v.strip()) for k, v in swap_table.items())
    slang = data.get("slang", False)
    if not isinstance(slang, bool):
        raise ConfigError(f"{toml_path}: 'slang' must be true or false")
    for key, on in (("fillers", bool(fillers)), ("fillers_each", fillers_each > 0), ("private_lead", private_lead),
                    ("slang", slang)):
        if on and not member.can("private"):  # both shape her private chat only
            raise ConfigError(f"{toml_path}: '{key}' needs 'private'")
    canon = ""
    if member.can("canon"):  # a herald's canon is his own file only (v5.1): common.md speaks to the room's speakers
        personal = Path(str(data["canon"]))
        canon = load_canon(personal) if member.type == "herald" else load_canon(COMMON_CANON, personal)
    canon_private = ""
    if member.can("canon") and member.can("private") and str(data.get("canon_private", "")).strip():
        canon_private = load_canon(Path(str(data["canon_private"])))  # missing or empty: refuses to start
    canon_backup = ""
    if member.can("canon") and member.can("fallback") and str(data.get("canon_backup", "")).strip():
        canon_backup = load_canon(Path(str(data["canon_backup"])))  # v5.26: missing or empty: refuses to start
    life = None
    if member.can("life"):
        life_path = Path(str(data["life"]))
        try:
            life = parse_life(life_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ConfigError(f"life story not found: {life_path}") from exc
        except LifeError as exc:
            raise ConfigError(f"{life_path}: {exc}") from exc
    life_private = None
    if life is not None and member.can("private") and str(data.get("life_private", "")).strip():
        private_path = Path(str(data["life_private"]))
        try:
            life_private = parse_life(private_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ConfigError(f"private life story not found: {private_path}") from exc
        except LifeError as exc:
            raise ConfigError(f"{private_path}: {exc}") from exc
    try:  # v5.27: her places, and her story's moves and nights checked against them
        places, night_place = parse_places(data.get("places"), str(toml_path))
        check_story(life, places, night_place, str(toml_path))
    except PlaceError as exc:
        raise ConfigError(str(exc)) from exc

    natal = ""
    if member.can("mood") or member.can("photos_fal"):
        natal_path = Path(str(data["natal"]))
        try:
            lines = natal_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError as exc:
            raise ConfigError(f"natal chart not found: {natal_path}") from exc
        natal = "\n".join(line for line in lines if not line.lstrip().startswith("#")).strip()
        if not natal:
            raise ConfigError(f"natal chart is empty: {natal_path}")

    theses: tuple = ()
    if member.can("pastlife"):
        theses_path = Path(str(data["memories"]))
        try:
            theses = parse_theses(theses_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ConfigError(f"past-life theses not found: {theses_path}") from exc
        except ThesesError as exc:
            raise ConfigError(f"{theses_path}: {exc}") from exc
        if not theses:
            raise ConfigError(f"past-life theses are empty: {theses_path}")

    voice_spec = ""
    if member.can("emotion"):  # v5.9: her palette of audio tags, next to her canon
        spec_path = Path(str(data["voice_spec"]))
        try:
            voice_spec = spec_path.read_text(encoding="utf-8").strip()
        except FileNotFoundError as exc:
            raise ConfigError(f"voice spec not found: {spec_path}") from exc
        if not voice_spec:
            raise ConfigError(f"voice spec is empty: {spec_path}")

    reading = ""
    if member.can("thoughts"):  # v5.12: what she reads, next to her canon; `#` lines are notes, never her words
        reading_path = Path(str(data["reading"]))
        try:
            lines = reading_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError as exc:
            raise ConfigError(f"reading file not found: {reading_path}") from exc
        reading = "\n".join(line for line in lines if not line.lstrip().startswith("#")).strip()
        if not reading:
            raise ConfigError(f"reading file is empty: {reading_path}")

    if env is None:
        load_dotenv()
        env = dict(os.environ)

    user_id = str(data["user_id"]).strip()
    localpart = user_id.split(":", 1)[0].lstrip("@")
    sim_id = str(data["simulation"]).strip()
    try:
        sim = load_registry(registry_path).get(sim_id)
    except RegistryError as exc:
        raise ConfigError(str(exc)) from exc
    if sim is None:
        raise ConfigError(f"{toml_path}: unknown simulation {sim_id!r}")
    if localpart not in sim.agents:
        raise ConfigError(f"{toml_path}: {localpart!r} is not an agent of {sim_id!r}")
    return AgentConfig(
        name=str(data["name"]).strip(),
        user_id=user_id,
        canon=canon,
        canon_private=canon_private,
        canon_backup=canon_backup,
        homeserver=_require(env, sim.endpoints["homeserver"]),
        room_id=_require(env, sim.endpoints["room"]),
        stage_room_id=env.get(sim.endpoints["stage"], "").strip() if "stage" in sim.endpoints else "",
        owner=_require(env, "OWNER"),
        password=_require(env, f"{localpart.upper()}_PASSWORD"),
        life=life,
        life_private=life_private,
        simulation=sim_id,
        type=member.type,
        engine=member.engine,
        capabilities=member.capabilities,
        natal=natal,
        theses=theses,
        voice_spec=voice_spec,
        reading=reading,
        places=places or None,
        night_place=night_place,
        play=member.play,
        fillers=fillers,
        never_open=never_open,
        private_lead=private_lead,
        fillers_each=fillers_each,
        slang=slang,
        fillers_it=fillers_it,
        swap=swap,
    )
