"""v4.7 (the owner, 2026-10-11): the agents' tunable settings — the schema, the panel's overrides in
state/settings.json, applied at an agent's start over the environment (code default < env < panel), and what each
agent runs with in state/<name>.settings.json."""
import json
import os
import re
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from agents.claude_sdk import forbidden_vars
from agents.moves import DEFAULT_WEIGHTS, WEIGHT_VARS
from agents.roster import load_roster
from agents.settings import (
    AGENT_GROUPS,
    BY_NAME,
    LIVE,
    OVERRIDES_FILE,
    SCHEMA,
    apply_overrides,
    concerns,
    effective,
    live_value,
    load_overrides,
    save_json,
    start,
    validate,
)

ROOM = load_roster("agora")
CODE = "\n".join(p.read_text(encoding="utf-8") for p in Path("agents").glob("*.py"))


def code_default(name):
    m = re.search(rf'(?:os\.environ\.get|env)\("{name}", "([^"]*)"\)', CODE)
    if m:
        return m.group(1)
    if name in WEIGHT_VARS.values():
        kind = next(k for k, v in WEIGHT_VARS.items() if v == name)
        return str(DEFAULT_WEIGHTS[kind])
    if name in LIVE and re.search(rf'live_value\([^)]*"{name}"', CODE):
        return BY_NAME[name].default  # v5.22: a live switch, read at each use with the schema's default
    if name == "GEMINI_MODEL":
        from agents.llm import MODEL
        return MODEL
    return None


@pytest.mark.parametrize("setting", SCHEMA, ids=lambda s: s.name)
def test_every_setting_is_read_by_the_agents_with_the_same_default(setting):
    found = code_default(setting.name)
    assert found is not None, f"{setting.name} is not read by the agents"
    assert validate(setting.name, found) == validate(setting.name, setting.default)
    assert validate(setting.name, setting.default)[1] is None                       # the default is valid


def test_no_secret_id_path_or_forbidden_name_is_tunable():
    for s in SCHEMA:
        assert not re.search(r"(_PASSWORD|_TOKEN|_KEY|SECRET|OAUTH)$", s.name), s.name
        assert s.name not in {"ROOM_ID", "OWNER", "TIMEZONE", "HOMESERVER", "CLAUDE_WORKSPACE", "CLAUDE_CONFIG_DIR"}
        assert not forbidden_vars({s.name: "x"}), s.name


@pytest.mark.parametrize("name,raw,ok,value", [
    ("MAX_BOT_TURNS", "8", True, "8"), ("MAX_BOT_TURNS", "8.5", False, None), ("MAX_BOT_TURNS", "0", False, None),
    ("BOT_REPLY_P", "0.70", True, "0.7"), ("BOT_REPLY_P", "nan", False, None), ("BOT_REPLY_P", "1.5", False, None),
    ("CAT_NUDGE_HOURS", "09-01", True, "09-01"), ("CAT_NUDGE_HOURS", "9to5", False, None),
    ("CLAUDE_MODEL", "sonnet", True, "sonnet"), ("CLAUDE_MODEL", "gpt", False, None),
    ("LOCATION", "Київ", True, "Київ"), ("LOCATION", "a\nb", False, None),
    ("GEMINI_API_KEY", "x", False, None),
])
def test_validate(name, raw, ok, value):
    v, why = validate(name, raw)
    assert (v is not None) is ok and v == value and (why is None) is ok


PEOPLE = {"ada", "bruno", "leon", "mia", "irma", "kira", "ustyna"}  # v5.5: the six persons, v6.3 Устина


@pytest.mark.parametrize("name,who", [
    ("MAX_BOT_TURNS", {*PEOPLE, "kit", "claude", "lili"}), ("CAT_REACT_P", {*PEOPLE, "kit", "claude", "lili"}),  # v8.1
    ("PERSONA_ASK_P", PEOPLE), ("MEMORY_DAYS", PEOPLE), ("CAT_NUDGE_IDLE_S", {"kit"}),
    ("CLAUDE_TIMEOUT_S", {"claude"}), ("CLAUDE_NEWS_EVERY_S", {"claude"}), ("GEMINI_MODEL", {*PEOPLE, "kit"}),
    ("LILI_INITIATIVE_IDLE_S", {"lili"}), ("LILI_INITIATIVE_HOURS", {"lili"}), ("LILI_INITIATIVE_PER_DAY", {"lili"}),
    ("PLAY_GM_SILENCE_S", {"claude"}), ("PLAY_GM_EVERY_N", {"claude"}),  # v10.2: the game master's alone
])
def test_a_setting_concerns_exactly_the_agents_it_changes(name, who):
    assert {k for k, m in ROOM.items() if concerns(BY_NAME[name], m)} == who


AGORA = SimpleNamespace(id="agora", kind="matrix-chat")


def test_every_setting_is_a_service_setting_or_an_agent_setting():
    """AGORA-078 (the owner, 2026-10-11): settings live under their service — the room's bound to matrix-chat — or
    are the agent's own."""
    service = {s.name for s in SCHEMA if s.service == "matrix-chat"}
    agent = {s.name for s in SCHEMA if s.service is None}
    assert service | agent == set(BY_NAME) and not service & agent
    assert {"MAX_BOT_TURNS", "CAT_NUDGE_IDLE_S", "PERSONA_ASK_P", "CLAUDE_NEWS_EVERY_S", "SESSION_IDLE_S"} <= service
    assert {"MEMORY_DAYS", "PLAN_MAX_WORDS", "LOCATION", "GEMINI_MODEL", "CLAUDE_MODEL", "CLAUDE_TIMEOUT_S"} <= agent


def test_the_simulations_then_the_agents_own_overrides_win_over_the_env_only_where_they_concern():
    env = {"MAX_BOT_TURNS": "3", "HISTORY_N": "40", "MEMORY_DAYS": "7"}
    overrides = {"services": {"agora": {"MAX_BOT_TURNS": "8", "CAT_NUDGE_IDLE_S": "900", "BOT_REPLY_P": "9",
                                        "MEMORY_DAYS": "3"},                       # an agent setting: out of scope
                              "portal": {"HISTORY_N": "99"}},                     # another simulation: not hers
                 "agents": {"ada": {"MEMORY_DAYS": "10", "MAX_BOT_TURNS": "1"},   # a service setting: out of scope
                            "bruno": {"MEMORY_DAYS": "2"}}}
    applied, ignored = apply_overrides(env, overrides, ROOM["ada"], AGORA)
    assert applied == ["MAX_BOT_TURNS", "MEMORY_DAYS"]
    assert sorted(ignored) == ["BOT_REPLY_P", "MAX_BOT_TURNS", "MEMORY_DAYS"]           # invalid / out of scope
    assert env == {"MAX_BOT_TURNS": "8", "HISTORY_N": "40", "MEMORY_DAYS": "10"}
    out = effective(env, ROOM["ada"], applied)
    assert out["MAX_BOT_TURNS"] == {"value": "8", "source": "panel"}
    assert out["HISTORY_N"] == {"value": "40", "source": "env"}
    assert out["REPLY_DELAY_S"] == {"value": "4", "source": "default"} and "CAT_NUDGE_IDLE_S" not in out
    env2 = {}
    assert apply_overrides(env2, overrides, ROOM["ada"], None)[0] == ["MEMORY_DAYS"]      # no registry: own only


def test_the_files_are_private_atomic_and_a_corrupt_one_means_none(tmp_path):
    path = tmp_path / "settings.json"
    save_json(path, {"services": {"agora": {"MAX_BOT_TURNS": "8"}}, "agents": {}})
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert load_overrides(path) == {"services": {"agora": {"MAX_BOT_TURNS": "8"}}, "agents": {}}
    empty = {"services": {}, "agents": {}}
    path.write_text("{torn", encoding="utf-8")
    assert load_overrides(path) == empty and load_overrides(tmp_path / "none.json") == empty
    path.write_text('{"MAX_BOT_TURNS": "8"}', encoding="utf-8")                          # the flat shape: none
    assert load_overrides(path) == empty


def test_an_agent_started_with_an_override_runs_with_it_and_says_so(tmp_path, monkeypatch, caplog):
    import logging

    from agents.agent import Agent
    from tests.test_first_sync import CFG, FakeLLM
    monkeypatch.setenv("MAX_BOT_TURNS", "3")
    monkeypatch.setenv("MEMORY_DAYS", "7")
    save_json(tmp_path / "settings.json", {"services": {"agora": {"MAX_BOT_TURNS": "7", "CAT_NUDGE_IDLE_S": "900"}},
                                           "agents": {"ada": {"MEMORY_DAYS": "3"}, "bruno": {"MEMORY_DAYS": "1"}}})
    caplog.set_level(logging.INFO)
    assert start(os.environ, tmp_path, CFG) == ["MAX_BOT_TURNS", "MEMORY_DAYS"]           # Ada: not the cat's
    assert "settings: overridden MAX_BOT_TURNS, MEMORY_DAYS" in caplog.text
    agent = Agent(CFG, llm=FakeLLM())
    assert agent.max_bot_turns == 7 and agent.memory_days == 3
    written = json.loads((tmp_path / "ada.settings.json").read_text(encoding="utf-8"))
    assert written["MAX_BOT_TURNS"] == {"value": "7", "source": "panel"} and "CAT_NUDGE_IDLE_S" not in written
    assert stat.S_IMODE(os.stat(tmp_path / "ada.settings.json").st_mode) == 0o600
    assert not any(k.endswith(("_PASSWORD", "_KEY")) for k in written)


def test_only_gemini_models_that_run_with_thinking_off():
    """v4.7 review #1: every Gemini call sends thinking_budget=0; 2.5 Pro cannot, so choosing it would silence Ada,
    Bruno and Кіт."""
    assert BY_NAME["GEMINI_MODEL"].choices == ("gemini-2.5-flash", "gemini-2.5-flash-lite")
    assert validate("GEMINI_MODEL", "gemini-2.5-pro")[0] is None


@pytest.mark.parametrize("raw", ["09-09", "0-0", "23-23", "24-01", "25-03"])
def test_an_hours_value_the_agent_cannot_use_is_refused(raw):
    """v4.7 review #2: «09-09» passed the pattern, then parse_hours raised in Agent.__init__ — a crash loop."""
    from agents.nudge import parse_hours
    assert validate("CAT_NUDGE_HOURS", raw)[0] is None and validate("CLAUDE_NEWS_HOURS", raw)[0] is None
    for ok in ("09-01", "09-22", "0-24"):
        assert validate("CAT_NUDGE_HOURS", ok)[0] == ok and parse_hours(ok)


def test_a_shared_setting_is_always_a_service_setting():
    """AGORA-078 review #5: a shared setting in the agent scope would let Ada and Bruno run different turns."""
    assert all(s.service for s in SCHEMA if s.scope == "shared")


def test_a_flat_or_hand_edited_file_is_named_not_applied(tmp_path, caplog):
    """AGORA-078 review #4: the v4.7-before-078 flat shape is read as no overrides — and now said by name."""
    import logging

    from tests.test_first_sync import CFG
    save_json(tmp_path / "settings.json", {"MAX_BOT_TURNS": "8", "services": {}, "agents": {}})
    caplog.set_level(logging.WARNING)
    env = {}
    assert start(env, tmp_path, CFG) == [] and "MAX_BOT_TURNS" not in env
    assert "settings: MAX_BOT_TURNS ignored — not under services/agents" in caplog.text


def test_a_herald_is_concerned_only_by_his_own_capabilities_settings():
    """v5.1: a turn setting, a persona's or the room's model never restarts Hermes."""
    from pathlib import Path

    from agents.roster import load_member
    hermes = load_member(Path("agents/hermes.toml"))
    for name in ("MAX_BOT_TURNS", "CAT_REACT_P", "PERSONA_ASK_P", "GEMINI_MODEL", "SESSION_IDLE_S", "MEMORY_DAYS"):
        assert not concerns(BY_NAME[name], hermes), name
    from agents.settings import Setting
    assert concerns(Setting("X", "int", "1", "g", "cap:digest", None, "x"), hermes)


def test_hermes_settings_are_the_chats_and_only_his():
    """v5.1: six service settings of the Matrix chat, scoped to `digest`; the voice id is letters and digits or
    empty (text only); his key is never tunable."""
    from pathlib import Path

    from agents.roster import load_member
    names = [s.name for s in SCHEMA if s.name.startswith("HERMES_")]
    assert names == ["HERMES_DIGEST_EVERY_S", "HERMES_DIGEST_MIN_MESSAGES", "HERMES_DIGEST_MAX_CHARS",
                     "HERMES_DIGEST_HOURS", "HERMES_TTS_MONTHLY_CHARS", "HERMES_VOICE_ID"]
    assert {(BY_NAME[n].service, BY_NAME[n].scope, BY_NAME[n].group) for n in names} == {("matrix-chat", "cap:digest", "hermes")}
    assert [BY_NAME[n].default for n in names] == ["14400", "5", "1500", "09-23", "150000", ""]
    hermes = load_member(Path("agents/hermes.toml"))
    client = {s.name for s in SCHEMA if s.scope == "client:claude-sdk"}  # v7.2: he is on the Claude client
    assert {s.name for s in SCHEMA if concerns(s, hermes)} == set(names) | client
    assert ROOM["hermes"] == hermes                                   # the registry lists him (AGORA-084)
    assert not {s.name for m in ROOM.values() if m is not ROOM["hermes"] for s in SCHEMA if concerns(s, m)} & set(names)
    assert "ELEVENLABS_API_KEY" not in BY_NAME
    assert validate("HERMES_VOICE_ID", "AbCdEf0123456789") == ("AbCdEf0123456789", None)
    assert validate("HERMES_VOICE_ID", "") == ("", None)
    assert validate("HERMES_VOICE_ID", "../x")[0] is None and validate("HERMES_VOICE_ID", "a b")[0] is None
    assert validate("HERMES_VOICE_ID", "abc123XYZ")[0] is None      # review #6: what the voice would refuse
    from agents.settings import VOICE_ID_RE
    from agents.voice import VOICE_ID_RE as voice_re
    assert voice_re is VOICE_ID_RE                                   # one pattern, shared
    assert validate("HERMES_DIGEST_HOURS", "09-23") == ("09-23", None)
    assert validate("HERMES_DIGEST_EVERY_S", "600")[0] is None  # at least an hour


def test_each_agents_voice_is_its_own_and_the_panel_overrides_one_agent(tmp_path, monkeypatch):
    """v5.3: VOICE_ID's base is the agent's <NAME>_VOICE_ID; an agent override changes only that agent."""
    import json as _json

    from agents.settings import start
    (tmp_path / "settings.json").write_text(_json.dumps({"services": {}, "agents": {"bruno": {
        "VOICE_ID": "PanelVoice0123456789", "VOICE_REPLY_P": "0.2"}}}))
    for name in ("ada", "bruno"):
        env = {"ADA_VOICE_ID": "AdaVoice0123456789", "BRUNO_VOICE_ID": "BrunoVoice012345678"}
        start(env, tmp_path, ROOM[name])
        runs = _json.loads((tmp_path / f"{name}.settings.json").read_text())
        assert runs["VOICE_ID"]["value"] == {"ada": "AdaVoice0123456789", "bruno": "PanelVoice0123456789"}[name]
        assert runs["VOICE_REPLY_P"]["value"] == {"ada": "1.0", "bruno": "0.2"}[name]
    assert {s.name for s in SCHEMA if concerns(s, ROOM["hermes"])} >= {"HERMES_VOICE_ID"}
    assert not {"VOICE_ID", "VOICE_REPLY_P", "VOICE_MONTHLY_CHARS"} & {s.name for s in SCHEMA if concerns(s, ROOM["hermes"])}
    assert BY_NAME["VOICE_MONTHLY_CHARS"].default == "200000" and BY_NAME["VOICE_REPLY_P"].default == "1.0"


def test_a_live_switch_is_the_agents_own_never_applied_at_the_start_and_read_at_each_use(tmp_path):
    """v5.22 (the owner, 2026-11-02: «зроби можливість такий трейс включати на адмін панелі»): `TRACE_CALLS` stands
    first in her tab, under Перемикачі; the start never puts it into the env, and `live_value` reads the panel's
    override at each use — the panel's, else the env, else the code default; an invalid one is not hers."""
    assert all(BY_NAME[n].service is None and BY_NAME[n].group == "switches" for n in LIVE)
    assert LIVE == {"TRACE_CALLS", "FALLBACK_ROUTE", "ANSWER_MODEL", "MEMORY_MODE", "VOICE_MESSAGES",  # v7.4, v7.6
                    "PRIVATE_NUDGE_MODEL"}  # 9.2.3
    assert AGENT_GROUPS[0] == ("switches", "Перемикачі")
    env = {}
    overrides = {"services": {}, "agents": {"kira": {"TRACE_CALLS": "on", "MEMORY_DAYS": "5"}}}
    assert apply_overrides(env, overrides, ROOM["kira"], AGORA) == (["MEMORY_DAYS"], []) and "TRACE_CALLS" not in env
    assert live_value(tmp_path, "kira", "TRACE_CALLS", {}) == "off"                       # no file: the default
    assert live_value(tmp_path, "kira", "TRACE_CALLS", {"TRACE_CALLS": "on"}) == "on"     # the env
    save_json(tmp_path / OVERRIDES_FILE, overrides)
    assert live_value(tmp_path, "kira", "TRACE_CALLS", {"TRACE_CALLS": "off"}) == "on"    # the panel's, at once
    save_json(tmp_path / OVERRIDES_FILE, {"services": {}, "agents": {"kira": {"TRACE_CALLS": "loud"}}})
    assert live_value(tmp_path, "kira", "TRACE_CALLS", {}) == "off"
    assert live_value(tmp_path, "ada", "TRACE_CALLS", {}) == "off"                        # another agent's: none


# --- v7.1: the Claude client's settings ----------------------------------------------------------------------------
CLIENT = ("CLAUDE_REPLY_MODEL", "CLAUDE_BACKGROUND_MODEL", "CLAUDE_CONCURRENCY", "CLAUDE_LIMIT_FALLBACK",
          "CLAUDE_THINKING", "CLAUDE_EFFORT", "CLAUDE_WARM")


def test_the_claude_clients_settings_concern_every_agent_on_it_but_claude_himself():
    from dataclasses import replace as swap
    ada_on_claude = swap(ROOM["ada"], engine="claude-sdk")
    hermes_on_claude = swap(ROOM["hermes"], engine="claude-sdk")
    for name in CLIENT:
        s = BY_NAME[name]
        assert s.scope == "client:claude-sdk" and s.group == "model" and s.service is None, name
        assert concerns(s, ada_on_claude) and concerns(s, hermes_on_claude), name
        assert not concerns(s, ROOM["ustyna"]) and not concerns(s, ROOM["claude"]), name  # Устина on Gemini until v7.4
    for name in ("CLAUDE_MODEL", "CLAUDE_TIMEOUT_S", "CLAUDE_CODE_MAX_OUTPUT_TOKENS"):  # Claude's own stay his
        assert concerns(BY_NAME[name], ROOM["claude"]) and not concerns(BY_NAME[name], ada_on_claude), name
    # v7.2 (code review v7.1 #9): Gemini's own settings reach the Claude client's fallback; never Claude himself
    for name in ("GEMINI_MODEL", "GEMINI_REPLY_MODEL", "GEMINI_THINKING_LEVEL", "REPLY_THINK_MAX_TOKENS"):
        assert concerns(BY_NAME[name], ada_on_claude) and concerns(BY_NAME[name], ROOM["ustyna"]), name
        assert not concerns(BY_NAME[name], ROOM["claude"]) and not concerns(BY_NAME[name], hermes_on_claude), name


@pytest.mark.parametrize("name,raw,ok", [("CLAUDE_REPLY_MODEL", "opus", True), ("CLAUDE_REPLY_MODEL", "gpt", False),
                                         ("CLAUDE_BACKGROUND_MODEL", "opus", False), ("CLAUDE_CONCURRENCY", "4", True),
                                         ("CLAUDE_CONCURRENCY", "9", False), ("CLAUDE_LIMIT_FALLBACK", "silent", True),
                                         ("CLAUDE_LIMIT_FALLBACK", "wait", False), ("CLAUDE_THINKING", "adaptive", True),
                                         ("CLAUDE_THINKING", "on", False), ("CLAUDE_EFFORT", "max", True),
                                         ("CLAUDE_EFFORT", "xhigh", False)])
def test_the_claude_clients_settings_are_validated(name, raw, ok):
    assert (validate(name, raw)[0] is not None) is ok


def test_both_shared_env_examples_carry_the_claude_clients_settings_at_their_defaults():
    for example in (".env.example", "server/.env.example"):
        values = dict(line.split("=", 1) for line in Path(example).read_text(encoding="utf-8").splitlines()
                      if "=" in line and not line.startswith("#"))
        assert {n: values.get(n) for n in CLIENT} == {n: BY_NAME[n].default for n in CLIENT}, example


def test_the_dev_run_gives_an_agent_on_claude_the_sdk():
    script = Path("scripts/run-agent.sh").read_text(encoding="utf-8")
    assert '''grep -qE '^engine[[:space:]]*=[[:space:]]*"claude-sdk"' "agents/$name.toml"''' in script
    assert 'exec uv run --group claude agents/agent.py "agents/$name.toml"' in script


def test_her_own_lines_rules_are_the_rooms_settings_in_their_own_group():
    """v8.3 (AGORA-273): the idle, the hours and the day's cap of Лілі's initiative — Agora's, under «Лілі в кімнаті»,
    read only by the member holding `initiative`; a bridge without it reads the shared settings alone."""
    from agents.settings import SERVICE_GROUPS
    names = ("LILI_INITIATIVE_IDLE_S", "LILI_INITIATIVE_HOURS", "LILI_INITIATIVE_PER_DAY")
    assert all((BY_NAME[n].service, BY_NAME[n].scope, BY_NAME[n].group) == ("matrix-chat", "cap:initiative", "lili")
               for n in names)
    assert ("lili", "Лілі в кімнаті") in SERVICE_GROUPS
    assert [BY_NAME[n].default for n in names] == ["1800", "09-23", "4"]
    assert validate("LILI_INITIATIVE_IDLE_S", "599")[0] is None and validate("LILI_INITIATIVE_PER_DAY", "0")[0] == "0"
    off = ROOM["lili"].__class__(**{**ROOM["lili"].__dict__, "capabilities": frozenset()})
    assert not any(concerns(BY_NAME[n], off) for n in names) and concerns(BY_NAME["MAX_BOT_TURNS"], off)


def test_the_game_masters_settings_are_the_rooms_and_both_examples_carry_them():
    """v10.2 (AGORA-295): the silence before he is called and the actor lines between his words — Agora's settings,
    read only by the member with `gm`, at their defaults in both shared examples."""
    names = ("PLAY_GM_SILENCE_S", "PLAY_GM_EVERY_N")
    assert [(BY_NAME[n].service, BY_NAME[n].scope, BY_NAME[n].default) for n in names] == [
        ("matrix-chat", "cap:gm", "15"), ("matrix-chat", "cap:gm", "4")]
    assert [validate("PLAY_GM_SILENCE_S", v)[0] is not None for v in ("3", "300", "2", "301")] == [True, True, False,
                                                                                                   False]
    assert [validate("PLAY_GM_EVERY_N", v)[0] is not None for v in ("1", "20", "0", "21")] == [True, True, False,
                                                                                               False]
    for example in (".env.example", "server/.env.example"):
        values = dict(line.split("=", 1) for line in Path(example).read_text(encoding="utf-8").splitlines()
                      if "=" in line and not line.startswith("#"))
        assert {n: values.get(n) for n in names} == {n: BY_NAME[n].default for n in names}, example
