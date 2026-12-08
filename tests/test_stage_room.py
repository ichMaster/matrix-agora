"""v10.1 (AGORA-288) — the Stage, Agora's second room: the filter and the joins per room, and each room its own
timeline and window. nio and Gemini faked; made-up lines only."""

import asyncio
import json
import logging
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

from agents.agent import Agent
from agents.config import AgentConfig
from agents.logic import should_handle, should_join_invite
from agents.plays import parse_play
from tests.test_plays import PLAY

OWNER = "@ich:agora.lan"
CFG = AgentConfig(name="Ада", user_id="@ada:agora.lan", canon="Канон.", homeserver="http://hs", room_id="!room",
                  owner=OWNER, password="pw", stage_room_id="!stage")
OTHERS = ("@bruno:agora.lan", "@claude:agora.lan", "@ada:agora.lan")
CAST = parse_play(PLAY)  # ada, bruno, lili


def h(*args, **kwargs):
    v = should_handle(*args, **kwargs)
    return v.handle, v.reason


def test_the_stage_with_no_play_is_ignored():
    assert h("!stage", OWNER, CFG, OTHERS) == (False, "no play")
    assert h("!stage", "@bruno:agora.lan", CFG, OTHERS)[1] == "no play"


def test_on_the_stage_an_actor_hears_every_allowlisted_line_of_its_play():
    assert h("!stage", OWNER, CFG, OTHERS, play=CAST) == (True, "stage")
    assert h("!stage", "@bruno:agora.lan", CFG, OTHERS, play=CAST) == (True, "stage")
    assert h("!stage", "@claude:agora.lan", CFG, OTHERS, play=CAST)[0]  # v10.2's game master
    assert h("!stage", "@ada:agora.lan", CFG, OTHERS, play=CAST)[1] == "own-message"
    assert h("!stage", "@eve:agora.lan", CFG, OTHERS, play=CAST)[1] == "sender-not-allowlisted"


def test_a_member_not_in_the_cast_ignores_the_stage():
    claude = replace(CFG, name="Claude", user_id="@claude:agora.lan")
    assert h("!stage", OWNER, claude, OTHERS, play=CAST) == (False, "not in the cast")


def test_agora_waits_for_an_actor_of_the_running_play_and_goes_on_for_the_rest():
    assert h("!room", OWNER, CFG, OTHERS, play=CAST) == (False, "on stage")
    claude = replace(CFG, name="Claude", user_id="@claude:agora.lan")
    assert h("!room", OWNER, claude, OTHERS, play=CAST) == (True, "ok")
    assert h("!room", OWNER, CFG, OTHERS) == (True, "ok")


def test_the_game_master_hears_every_allowlisted_line_of_the_stage_play_or_not():
    """v10.2 (AGORA-296): `gm` — he opens a play there and runs it; Agora is his as ever."""
    gm = replace(CFG, name="Клод", user_id="@claude:agora.lan", type="assistant",
                 capabilities=frozenset({"news", "voice", "gm"}))
    assert h("!stage", OWNER, gm, OTHERS) == (True, "gm")
    assert h("!stage", "@bruno:agora.lan", gm, OTHERS, play=CAST) == (True, "gm")
    assert h("!stage", "@claude:agora.lan", gm, OTHERS, play=CAST)[1] == "own-message"
    assert h("!stage", "@eve:agora.lan", gm, OTHERS)[1] == "sender-not-allowlisted"
    assert h("!room", OWNER, gm, OTHERS, play=CAST) == (True, "ok")
    assert h("!stage", OWNER, replace(gm, stage_room_id=""), OTHERS)[1] == "foreign-room"


def test_with_no_stage_configured_the_stage_is_a_foreign_room():
    plain = replace(CFG, stage_room_id="")
    assert h("!stage", OWNER, plain, OTHERS, play=CAST)[1] == "foreign-room"
    assert h("!room", OWNER, plain, OTHERS, play=CAST) == (True, "ok")  # no Stage: Agora as ever
    assert not should_join_invite("!stage", OWNER, plain)


def test_every_member_but_the_cat_joins_the_stage_on_the_owners_invite():
    assert should_join_invite("!stage", OWNER, CFG)
    assert should_join_invite("!stage", OWNER, replace(CFG, type="herald"))
    assert should_join_invite("!stage", OWNER, replace(CFG, type="assistant"))
    assert not should_join_invite("!stage", OWNER, replace(CFG, type="creature"))
    assert not should_join_invite("!stage", "@bruno:agora.lan", CFG)


# --- the agent: each room its own state ------------------------------------------------------------------------------
def make_agent(tmp_path, cfg=CFG):
    from tests.test_first_sync import FakeLLM, v44_room
    agent = Agent(cfg, llm=FakeLLM(), roster=v44_room())
    agent.client = SimpleNamespace(room_send=AsyncMock(), join=AsyncMock(), room_leave=AsyncMock(),
                                   room_typing=AsyncMock())
    agent.plays_canon = tmp_path / "canon"
    agent.started = True
    return agent


def run_play(agent, status="running", started_ms=0):
    agent.plays_canon.mkdir(parents=True, exist_ok=True)
    (agent.plays_canon / "klyuch.md").write_text(PLAY, encoding="utf-8")
    agent.plays_dir.mkdir(parents=True, exist_ok=True)
    (agent.plays_dir / "klyuch.run.json").write_text(json.dumps({"play": "klyuch", "status": status,
                                                                  "started_ms": started_ms}), encoding="utf-8")


def line(room, sender, body, eid, ts):
    return SimpleNamespace(room_id=room), SimpleNamespace(sender=sender, body=body, event_id=eid,
                                                          server_timestamp=ts)


def test_a_stage_line_never_enters_agoras_window_nor_an_agora_line_the_stages(tmp_path):
    agent = make_agent(tmp_path)
    asyncio.run(agent.on_message(*line("!stage", OWNER, "Завіса!", "$s1", 1000)))
    asyncio.run(agent.on_message(*line("!room", "@bruno:agora.lan", "Що в Агорі?", "$a1", 2000)))
    assert [(s.speaker, s.text) for s in agent.stage.lines] == [("Ich", "Завіса!")]
    assert [text for _, text in agent.history] == ["Що в Агорі?"]
    assert [e[2] for e in agent.timeline] == ["$a1"]
    assert agent.stage.timeline(0) == [("Ich", 1000, "$s1", False)]


def test_outside_a_play_the_stage_is_ignored_and_logged_without_its_text(tmp_path, caplog):
    agent = make_agent(tmp_path)
    with caplog.at_level(logging.INFO, logger="agent"):
        asyncio.run(agent.on_message(*line("!stage", OWNER, "Таємний рядок", "$s1", 1000)))
    assert "ignored: no play (room !stage)" in caplog.text and "Таємний" not in caplog.text
    agent.client.room_send.assert_not_awaited()


def test_while_its_play_runs_an_actor_ignores_agora_but_still_sees_it(tmp_path, caplog):
    agent = make_agent(tmp_path)
    run_play(agent)
    with caplog.at_level(logging.INFO, logger="agent"):
        asyncio.run(agent.on_message(*line("!room", OWNER, "Адо, ти тут?", "$a1", 5000)))
    assert "ignored: on stage (room !room)" in caplog.text
    assert [text for _, text in agent.history] == ["Адо, ти тут?"]      # back from the Stage, it knows
    agent.client.room_send.assert_not_awaited()
    run_play(agent, status="done")
    assert agent.play_now() is None


def test_joining_the_stage_never_makes_it_the_private_room(tmp_path):
    kira = replace(CFG, name="Кіра", user_id="@kira:agora.lan",
                   capabilities=frozenset({*CFG.capabilities, "private"}))
    agent = make_agent(tmp_path, kira)
    agent.join_room = AsyncMock(return_value=True)
    agent._move_private_room = AsyncMock()
    invite = SimpleNamespace(state_key="@kira:agora.lan", membership="invite", sender=OWNER)
    asyncio.run(agent.on_invite(SimpleNamespace(room_id="!stage"), invite))
    agent.join_room.assert_awaited_once_with("!stage")
    agent._move_private_room.assert_not_awaited()


def test_the_cat_leaves_the_stages_invite(tmp_path):
    cat = replace(CFG, name="Кіт", user_id="@kit:agora.lan", type="creature")
    agent = make_agent(tmp_path, cat)
    agent.join_room = AsyncMock(return_value=True)
    invite = SimpleNamespace(state_key="@kit:agora.lan", membership="invite", sender=OWNER)
    asyncio.run(agent.on_invite(SimpleNamespace(room_id="!stage"), invite))
    agent.join_room.assert_not_awaited()
    agent.client.room_leave.assert_awaited_once_with("!stage")


def test_the_stages_backlog_seeds_its_own_window(tmp_path):
    from nio import RoomMessageText
    agent = make_agent(tmp_path)

    def text(eid, sender, body, ts):
        return RoomMessageText.from_dict({"event_id": eid, "sender": sender, "origin_server_ts": ts,
                                          "type": "m.room.message", "content": {"msgtype": "m.text", "body": body}})
    chunk = [text("$2", "@bruno:agora.lan", "Друга", 2000), text("$1", OWNER, "Перша", 1000)]  # newest first
    agent.client.room_messages = AsyncMock(return_value=SimpleNamespace(chunk=chunk, end=None))
    asyncio.run(agent.stage_backfill("tok"))
    assert [(s.event_id, s.text) for s in agent.stage.lines] == [("$1", "Перша"), ("$2", "Друга")]
    assert agent.client.room_messages.await_args.args[0] == "!stage"
    assert agent.history == []


def test_a_restart_during_a_play_seeds_every_line_since_its_start(tmp_path):
    """Code review v10.1 #1: the Stage's caps and order count every line of the play — a restart pages its backlog back
    to the run's start, not just `HISTORY_N` lines, so the restarted actor counts as every other one does."""
    from nio import RoomMessageText
    agent = make_agent(tmp_path)
    agent.history_n = 40

    def text(n):
        return RoomMessageText.from_dict({"event_id": f"${n}", "sender": "@bruno:agora.lan", "origin_server_ts": n,
                                          "type": "m.room.message", "content": {"msgtype": "m.text", "body": "Ще"}})
    pages = {"tok": ([text(n) for n in range(300, 200, -1)], "p2"),       # newest first, 100 a page
             "p2": ([text(n) for n in range(200, 100, -1)], "p3"),
             "p3": ([text(n) for n in range(100, 0, -1)], "p4")}

    async def messages(room, start, direction, limit):
        chunk, end = pages[start]
        return SimpleNamespace(chunk=chunk, end=end)
    agent.client.room_messages = AsyncMock(side_effect=messages)
    run_play(agent, started_ms=150)
    asyncio.run(agent.stage_backfill("tok"))
    assert [c.kwargs["start"] for c in agent.client.room_messages.await_args_list] == ["tok", "p2"]  # past the start
    assert [s.ts_ms for s in agent.stage.lines] == list(range(150, 301))                           # the whole play
    assert len(agent.stage.timeline(150)) == 151                                                    # what caps count

    fresh = make_agent(tmp_path)                                                                    # no play: as before
    fresh.history_n = 40
    fresh.client.room_messages = AsyncMock(side_effect=messages)
    (fresh.plays_dir / "klyuch.run.json").unlink()
    asyncio.run(fresh.stage_backfill("tok"))
    assert fresh.client.room_messages.await_count == 1
    assert fresh.client.room_messages.await_args.kwargs["limit"] == 40
    assert [s.ts_ms for s in fresh.stage.lines] == list(range(261, 301))
