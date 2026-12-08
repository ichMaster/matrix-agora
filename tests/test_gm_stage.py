"""v10.2 (AGORA-296) — the Stage for the game master: the owner's «Завіса!» opens the latest approved play — its run
state written by his process alone before the cast line goes out —, «Стоп» stops it, an unfit play or a second start
opens nothing. nio and the SDK faked; a made-up play and made-up lines only."""

import asyncio
import json
import logging
import os
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from agents.agent import Agent
from agents.plays import load_run
from agents.roster import load_roster
from tests.test_claude_sdk import RecordingResponder, claude_cfg
from tests.test_plays import PLAY
from tests.test_stage_room import OWNER, line, make_agent

CAST_LINE = "Дійові особи і виконавці: Соломія — Ада; Остап — Бруно; Віра — Лілі."
SECRETS = ("Ключ", "Соломі", "Остап", "Віра", "пилюка", "горищ")


@pytest.fixture
def gm(tmp_path, monkeypatch):
    return make_gm(tmp_path, monkeypatch)


def make_gm(tmp_path, monkeypatch):
    """Claude's agent with `gm`, on the real roster, the made-up play in his canon; what he sends kept with the run
    files that stood at that moment."""
    for k in [k for k in os.environ if k.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_"))]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oat")
    cfg = replace(claude_cfg(), capabilities=frozenset({"news", "voice", "gm"}), stage_room_id="!stage")
    agent = Agent(cfg, roster=load_roster("agora"))
    agent.responder = RecordingResponder()
    sent: list[tuple[str, dict, list[str]]] = []

    async def room_send(room_id, message_type, content):
        sent.append((room_id, content, sorted(p.name for p in agent.plays_dir.glob("*.run.json"))))
    agent.client = SimpleNamespace(room_send=AsyncMock(side_effect=room_send), room_typing=AsyncMock(),
                                   join=AsyncMock(), room_leave=AsyncMock())
    agent.sent = sent
    agent.memory_file = tmp_path / "state" / "claude.memory.md"
    agent.plays_canon = tmp_path / "canon"
    agent.plays_canon.mkdir()
    (agent.plays_canon / "klyuch.md").write_text(PLAY, encoding="utf-8")
    agent.started = True
    return agent


def hear(agent, *events):
    async def go():
        for room, sender, body, eid, ts in events:
            await agent.on_message(*line(room, sender, body, eid, ts))
        while agent._tasks:
            await asyncio.gather(*list(agent._tasks))
    asyncio.run(go())


def runs(agent):
    return {p.name: load_run(p) for p in sorted(agent.plays_dir.glob("*.run.json"))}


def test_the_owners_start_opens_the_latest_approved_play_and_names_its_cast(gm, caplog):
    with caplog.at_level(logging.INFO):
        hear(gm, ("!stage", OWNER, "Завіса!", "$s1", 1000))
    run = runs(gm)["klyuch-1000.run.json"]
    assert (run.play, run.status, run.act, run.started_ms) == ("klyuch", "running", 1, 1000)
    assert gm.sent == [("!stage", {"msgtype": "m.text", "body": CAST_LINE}, ["klyuch-1000.run.json"])]  # state first
    assert "play: started klyuch" in caplog.text
    assert all(s not in caplog.text for s in SECRETS)


def test_outside_a_play_only_the_owners_start_words_act(gm, caplog):
    with caplog.at_level(logging.INFO):
        hear(gm, ("!stage", "@bruno:agora.lan", "Завіса!", "$s1", 1000),
             ("!stage", OWNER, "Завіса впала?", "$s2", 2000), ("!stage", OWNER, "Стоп", "$s3", 3000))
    assert runs(gm) == {} and gm.sent == []
    assert caplog.text.count("ignored: no play") == 3


def test_a_play_that_does_not_fit_or_none_approved_opens_nothing(gm, caplog):
    (gm.plays_canon / "klyuch.md").write_text(PLAY.replace("- lili → Віра", "- nobody → Віра"), encoding="utf-8")
    with caplog.at_level(logging.INFO):
        hear(gm, ("!stage", OWNER, "Завіса!", "$s1", 1000))
    assert runs(gm) == {} and gm.sent == [] and "play: klyuch not fit (1 problems)" in caplog.text
    (gm.plays_canon / "klyuch.md").write_text(PLAY, encoding="utf-8")
    gm.play_actor_lines = 1                                     # its acts plan more than 1 × 3 lines
    hear(gm, ("!stage", OWNER, "Завіса!", "$s2", 2000))
    assert runs(gm) == {} and "play: klyuch not fit" in caplog.text
    (gm.plays_canon / "klyuch.md").write_text(PLAY.replace("Статус: approved", "Статус: draft"), encoding="utf-8")
    gm.play_actor_lines = 120
    with caplog.at_level(logging.INFO):
        hear(gm, ("!stage", OWNER, "Починаймо!", "$s3", 3000))
    assert runs(gm) == {} and "play: none approved" in caplog.text
    assert all(s not in caplog.text for s in SECRETS)


def test_a_start_during_a_play_opens_nothing_and_stop_ends_it(gm, caplog):
    with caplog.at_level(logging.INFO):
        hear(gm, ("!stage", OWNER, "Завіса!", "$s1", 1000), ("!stage", OWNER, "Завіса!", "$s2", 2000))
    assert list(runs(gm)) == ["klyuch-1000.run.json"] and len(gm.sent) == 1
    assert "play: already running" in caplog.text
    gm.stage.add("Ада", "Де ключ?", 2500, "$s3")
    gm.stage.add("Клод", "Сутеніє.", 2600, "$s4")                # his own: no actor's line
    hear(gm, ("!stage", "@bruno:agora.lan", "Стоп", "$s5", 3000))     # an actor's «Стоп» is a line of the play
    assert runs(gm)["klyuch-1000.run.json"].status == "running"
    with caplog.at_level(logging.INFO):
        hear(gm, ("!stage", OWNER, "Стоп!", "$s6", 4000))
    run = runs(gm)["klyuch-1000.run.json"]
    assert (run.status, run.ended_ms, run.lines) == ("stopped", 4000, 2)
    assert "play: stopped klyuch (2 lines)" in caplog.text
    hear(gm, ("!stage", OWNER, "Завіса!", "$s7", 5000))             # a second run: its own file
    assert sorted(runs(gm)) == ["klyuch-1000.run.json", "klyuch-5000.run.json"]


def test_only_the_game_masters_process_writes_a_run_and_every_actor_sees_it(gm, tmp_path):
    actor = make_agent(tmp_path)                                     # Ада, sharing the state folder
    actor.memory_file = gm.memory_file
    actor.plays_canon = gm.plays_canon
    hear(actor, ("!stage", OWNER, "Завіса!", "$s1", 1000))
    assert runs(actor) == {}                                         # an actor never writes one
    hear(gm, ("!stage", OWNER, "Завіса!", "$s1", 1000))
    assert actor.play_now()[0].key == "klyuch@1000"
    hear(actor, ("!stage", OWNER, "Стоп", "$s2", 2000))
    assert actor.play_now() is not None                              # only his process stops it
    hear(gm, ("!stage", OWNER, "Стоп", "$s2", 2000))
    assert actor.play_now() is None
    assert json.loads((gm.plays_dir / "klyuch-1000.run.json").read_text(encoding="utf-8"))["status"] == "stopped"
