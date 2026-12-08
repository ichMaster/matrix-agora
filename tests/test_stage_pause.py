"""v10.1 (AGORA-291) — the Agora pause: while a play runs nobody speaks first — the cat's nudges, Claude's news and a
companion's lines written first wait (`waiting: a play`, said once) and come back after it; her private answers and
Agora's answers go on. The due rules and the speaking itself faked; made-up lines only."""

import asyncio
import json
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from agents import agent as agent_module
from tests.test_stage_room import CFG, make_agent, run_play


def end_play(agent, status="done"):
    (agent.plays_dir / "klyuch.run.json").write_text(json.dumps({"play": "klyuch", "status": status}),
                                                     encoding="utf-8")


@pytest.fixture
def speaker(tmp_path, monkeypatch):
    """One agent with every way to speak first, each due at once — only a play holds it."""
    agent = make_agent(tmp_path, replace(CFG, capabilities=CFG.capabilities | {"nudge", "news", "private"}))
    monkeypatch.setattr(agent_module, "nudge_due", lambda *a, **k: True)
    monkeypatch.setattr(agent_module, "private_nudge_due", lambda *a, **k: True)
    monkeypatch.setattr(agent_module, "awake_at", lambda *a, **k: True)
    agent.nudge = AsyncMock(return_value=("memory", True))
    agent.news = AsyncMock(return_value=True)
    agent.private_reply = AsyncMock(return_value=True)
    agent.private_room = "!private"
    agent.private_history = [("Ich", "Привіт")]
    agent.started_ms = 0
    return agent


@pytest.mark.parametrize("path,act", [("maybe_nudge", "nudge"), ("maybe_news", "news"),
                                      ("maybe_private_nudge", "private_reply")])
def test_each_way_to_speak_first_waits_for_the_play_and_comes_back_after_it(speaker, path, act):
    run_play(speaker)
    assert asyncio.run(getattr(speaker, path)()) is False
    getattr(speaker, act).assert_not_awaited()
    end_play(speaker)
    assert asyncio.run(getattr(speaker, path)()) is True
    getattr(speaker, act).assert_awaited_once()


@pytest.mark.parametrize("status", ["done", "stopped"])
def test_a_play_that_ended_or_was_stopped_holds_nothing(speaker, status):
    run_play(speaker)
    end_play(speaker, status)
    assert asyncio.run(speaker.maybe_nudge()) is True


def test_without_a_stage_nothing_waits(tmp_path, monkeypatch, speaker):
    run_play(speaker)
    speaker.cfg = replace(speaker.cfg, stage_room_id="")
    assert asyncio.run(speaker.maybe_news()) is True


def test_the_wait_is_said_once_a_play_never_with_its_title(speaker, caplog):
    run_play(speaker)
    with caplog.at_level("INFO"):
        for _ in range(3):
            asyncio.run(speaker.maybe_nudge())
    assert caplog.text.count("waiting: a play") == 1 and "Ключ" not in caplog.text


def test_her_private_answers_go_on_during_a_play(speaker):
    async def go():
        speaker.on_private(type("E", (), {"sender": CFG.owner, "body": "Ти де?", "event_id": "$p1",
                                           "server_timestamp": 5000})())
        assert speaker._private_pending  # her answer is on its way, the play aside
        for task in list(speaker._tasks):
            task.cancel()
    run_play(speaker)
    assert speaker.waiting_for_play()
    asyncio.run(go())
